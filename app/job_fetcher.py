"""Fetch a job posting page and read basic details from its public metadata.

Only the Python standard library is used. The module has three parts:

1. URL safety     validate_url() and resolve_public_address()  (SSRF protection)
2. Downloading    download_html()                          (timeouts, size cap, redirects)
3. Extraction     extract_job_info()                       (schema.org JobPosting JSON-LD)

The extraction never guesses. A value is returned only if the page states it
explicitly. Everything else stays None.
"""
import http.client
import ipaddress
import json
import logging
import re
import socket
import ssl
import time
from dataclasses import dataclass
from datetime import date
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import certifi

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 5  # per network operation
TOTAL_SECONDS = 10  # whole download, protects against servers that send data very slowly
MAX_BYTES = 1_000_000
MAX_REDIRECTS = 3
MAX_URL_LENGTH = 2048
MAX_FIELD_LENGTH = 100  # same limit the API applies to company, role and location
USER_AGENT = "InternshipTracker/1.0 (personal student project)"
HTML_TYPES = ("text/html", "application/xhtml+xml")

GENERIC_FAILURE = "Couldn't retrieve job details automatically. Please enter them manually."
NOTHING_FOUND = "No job details were found on that page. Please enter them manually."


class JobFetchError(Exception):
    """Base class for every expected failure while fetching a page."""


class UnsafeURLError(JobFetchError):
    """The URL is malformed or points somewhere we must not connect to."""


class FetchBlocked(JobFetchError):
    """The website refused automated access (401, 403, 429). We do not try to get around it."""


class FetchFailed(JobFetchError):
    """Any other problem: wrong content type, bad redirect, server error."""


# ---------------------------------------------------------------------------
# 1. URL safety (SSRF protection)
# ---------------------------------------------------------------------------

def validate_url(url: str) -> str:
    """Check the URL's shape and return its hostname. Raises UnsafeURLError."""
    if not isinstance(url, str) or not url or len(url) > MAX_URL_LENGTH:
        raise UnsafeURLError("invalid length")
    try:
        parts = urlsplit(url.strip())
        parts.port  # accessing .port raises ValueError for a bad port number
    except ValueError as error:
        raise UnsafeURLError("malformed URL") from error
    if parts.scheme not in ("http", "https"):
        raise UnsafeURLError("only http and https are allowed")
    if not parts.hostname:
        raise UnsafeURLError("missing hostname")
    if parts.username or parts.password:
        raise UnsafeURLError("credentials in URL are not allowed")
    return parts.hostname


def is_public_address(address: str) -> bool:
    """True only for normal public internet addresses (IPv4 or IPv6)."""
    ip = ipaddress.ip_address(address.split("%")[0])  # drop IPv6 zone id like %en0
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 is really 127.0.0.1
    # is_global is False for loopback, private, link-local (169.254.x.x, the
    # cloud metadata address), reserved, multicast and unspecified addresses.
    return ip.is_global


def resolve_public_address(hostname: str) -> str:
    """Resolve the hostname and return ONE address, but only if EVERY address is public.

    The caller must connect to the returned address, not to the hostname again
    (see _open_once). Resolving a second time would let a hostile DNS server
    answer with a public address for our check and a private one for the real
    connection (DNS rebinding).
    """
    try:
        results = socket.getaddrinfo(hostname, None)
    except socket.gaierror as error:
        raise FetchFailed("host could not be resolved") from error
    addresses = [item[4][0] for item in results]
    if not addresses or not all(is_public_address(a) for a in addresses):
        raise UnsafeURLError("address is not public")
    return addresses[0]


# ---------------------------------------------------------------------------
# 2. Downloading
# ---------------------------------------------------------------------------

@dataclass
class RawResponse:
    status: int
    location: str | None = None
    content_type: str | None = None
    charset: str | None = None
    body: bytes = b""


def _ssl_context() -> ssl.SSLContext:
    """TLS settings: certificates AND hostnames are always verified.

    The trusted root certificates come from the certifi package instead of the
    operating system. Python from python.org on macOS ships without usable
    system certificates, which made every HTTPS request fail with
    CERTIFICATE_VERIFY_FAILED. Using certifi makes the app behave the same on
    a laptop, in Docker and in Kubernetes. Verification is NOT disabled.
    """
    return ssl.create_default_context(cafile=certifi.where())


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """Connects to a fixed IP address while keeping the real hostname for the Host header."""

    def __init__(self, host, port, ip, timeout):
        super().__init__(host, port, timeout=timeout)
        self._ip = ip

    def connect(self):
        # No DNS lookup happens here: the address was already checked by us.
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Same, for HTTPS. The certificate is still checked against the hostname (SNI)."""

    def __init__(self, host, port, ip, timeout):
        super().__init__(host, port, timeout=timeout, context=_ssl_context())
        self._ip = ip

    def connect(self):
        raw = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def _open_once(url: str, ip: str) -> RawResponse:
    """Make exactly one HTTP request to the already-validated address `ip`.

    http.client never follows redirects and ignores proxy environment
    variables, so nothing can route around our address checks. No cookies are
    sent. Network details live here so tests can replace this function.
    """
    parts = urlsplit(url)
    secure = parts.scheme == "https"
    port = parts.port or (443 if secure else 80)
    connection_class = _PinnedHTTPSConnection if secure else _PinnedHTTPConnection
    connection = connection_class(parts.hostname, port, ip, TIMEOUT_SECONDS)
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    try:
        connection.request(
            "GET", target, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
        )
        response = connection.getresponse()
        if response.status != 200:  # redirects and errors: the body is not needed
            return RawResponse(status=response.status, location=response.getheader("Location"))

        started = time.monotonic()
        chunks, size = [], 0
        while size < MAX_BYTES:
            chunk = response.read(min(65536, MAX_BYTES - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if time.monotonic() - started > TOTAL_SECONDS:
                raise FetchFailed("download took too long")
        return RawResponse(
            status=response.status,
            content_type=response.headers.get_content_type(),
            charset=response.headers.get_content_charset(),
            body=b"".join(chunks),
        )
    finally:
        connection.close()


def download_html(url: str) -> str:
    """Download a page as text, checking every address along the redirect chain."""
    current = url.strip()
    for _ in range(MAX_REDIRECTS + 1):
        # Both steps run again for every redirect target. The connection then
        # goes to this exact address, so DNS cannot change its answer in between.
        ip = resolve_public_address(validate_url(current))
        raw = _open_once(current, ip)

        if raw.status in (301, 302, 303, 307, 308):
            if not raw.location:
                raise FetchFailed("redirect without location")
            current = urljoin(current, raw.location)
            continue
        if raw.status in (401, 403, 429):
            raise FetchBlocked(f"site refused access ({raw.status})")
        if raw.status != 200:
            raise FetchFailed(f"unexpected status {raw.status}")
        if raw.content_type not in HTML_TYPES:
            raise FetchFailed("not an HTML page")
        return raw.body.decode(raw.charset or "utf-8", errors="replace")
    raise FetchFailed("too many redirects")


# ---------------------------------------------------------------------------
# 3. Extraction from schema.org JobPosting JSON-LD
# ---------------------------------------------------------------------------

class _JsonLdCollector(HTMLParser):
    """Collects the text inside <script type="application/ld+json"> tags."""

    def __init__(self):
        super().__init__()
        self.blocks: list[str] = []
        self._inside = False

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
            self._inside = True
            self.blocks.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self._inside = False

    def handle_data(self, data):
        if self._inside:
            self.blocks[-1] += data


def _clean(value) -> str | None:
    """Return a tidy single-line string, or None if empty or too long to be valid.

    Over-long values are dropped instead of cut, because a cut-off company
    name would be wrong information.
    """
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", " ", unescape(value)).strip()
    if not text or len(text) > MAX_FIELD_LENGTH:
        return None
    return text


def _find_job_posting(node) -> dict | None:
    """Search parsed JSON-LD (object, list or @graph) for a JobPosting."""
    if isinstance(node, list):
        for item in node:
            found = _find_job_posting(item)
            if found:
                return found
    elif isinstance(node, dict):
        types = node.get("@type")
        types = types if isinstance(types, list) else [types]
        if "JobPosting" in types:
            return node
        return _find_job_posting(node.get("@graph"))
    return None


def _first(value):
    """JSON-LD fields may be a single item or a list. Use the first item."""
    return value[0] if isinstance(value, list) and value else value


def _company(posting: dict) -> str | None:
    org = _first(posting.get("hiringOrganization"))
    return _clean(org.get("name")) if isinstance(org, dict) else _clean(org)


def _location(posting: dict) -> str | None:
    place = _first(posting.get("jobLocation"))
    address = place.get("address") if isinstance(place, dict) else None
    if isinstance(address, str):
        return _clean(address)
    if isinstance(address, dict):
        country = address.get("addressCountry")
        if isinstance(country, dict):
            country = country.get("name")
        parts = [_clean(address.get("addressLocality")), _clean(address.get("addressRegion")), _clean(country)]
        unique = []  # "Göteborg, Göteborg" -> "Göteborg" (same text repeated, nothing added)
        for part in parts:
            if part and part.casefold() not in [u.casefold() for u in unique]:
                unique.append(part)
        joined = ", ".join(unique)
        if joined:
            return _clean(joined)
    # The page explicitly declares the job as remote.
    if str(posting.get("jobLocationType", "")).upper() == "TELECOMMUTE":
        return "Remote"
    return None


# --- Deadline: validThrough first, then an explicit sentence in the description ---

_MONTHS = {
    # Swedish and English month names. Only full names, to avoid false matches.
    "januari": 1, "februari": 2, "mars": 3, "april": 4, "maj": 5, "juni": 6, "juli": 7,
    "augusti": 8, "september": 9, "oktober": 10, "november": 11, "december": 12,
    "january": 1, "february": 2, "march": 3, "may": 5, "june": 6, "july": 7,
    "august": 8, "october": 10,
}
_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))

# Phrases that explicitly introduce an application deadline.
_DEADLINE_PHRASE_RE = re.compile(
    r"sista\s+ansökningsdag(?:en)?|sista\s+ansökningsdatum|ansök\s+senast|"
    r"application\s+deadline|closing\s+date|deadline\s+to\s+apply|apply\s+by",
    re.IGNORECASE,
)

# Three date shapes: 2026-11-30 | 30 november [2026] | November 30[, 2026]
_DATE_RE = re.compile(
    rf"""
    (?P<y1>\d{{4}})-(?P<m1>\d{{2}})-(?P<d1>\d{{2}})
    |
    (?P<d2>\d{{1,2}})(?::[ea]|st|nd|rd|th)?\s+(?:of\s+)?(?P<mon2>{_MONTH_NAMES})\b(?:,?\s+(?P<y2>\d{{4}}))?
    |
    (?P<mon3>{_MONTH_NAMES})\s+(?P<d3>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y3>\d{{4}}))?
    """,
    re.IGNORECASE | re.VERBOSE,
)

MAX_GAP_CHARS = 40  # how much text may sit between the phrase and the date ("är den", ": ", " is ")
MAX_DAYS_AFTER_POSTED = 180  # a year-less date must fall within this window after datePosted


class _TextCollector(HTMLParser):
    """Turns an HTML fragment (the job description) into plain text."""

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data):
        self.parts.append(data)


def _plain_text(html_fragment: str) -> str:
    collector = _TextCollector()
    try:
        collector.feed(html_fragment)
    except Exception:
        return ""
    return re.sub(r"\s+", " ", " ".join(collector.parts)).strip()


def _posted_date(posting: dict) -> date | None:
    value = posting.get("datePosted")
    if isinstance(value, str) and re.match(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _date_from_match(match: re.Match, posted: date | None) -> date | None:
    """Build a real date from a regex match, or None if it cannot be done reliably."""
    g = match.groupdict()
    try:
        if g["y1"]:
            return date(int(g["y1"]), int(g["m1"]), int(g["d1"]))
        day = int(g["d2"] or g["d3"])
        month = _MONTHS[(g["mon2"] or g["mon3"]).lower()]
        year = g["y2"] or g["y3"]
        if year:
            return date(int(year), month, day)  # the text states the year
        # No year in the text. The only reliable anchor is the posting date: a
        # deadline cannot come before the job was posted. Without datePosted we
        # do not guess (today's date would be wrong for old cached pages).
        if posted is None:
            return None
        candidate = date(posted.year, month, day)
        if candidate < posted:
            candidate = date(posted.year + 1, month, day)
        if (candidate - posted).days > MAX_DAYS_AFTER_POSTED:
            return None  # too far away to be sure which year was meant
        return candidate
    except ValueError:  # impossible dates such as 31 november
        return None


def _deadline_from_text(posting: dict) -> str | None:
    """Find a date in the description, only right after an explicit deadline phrase."""
    description = posting.get("description")
    if not isinstance(description, str):
        return None
    text = _plain_text(description)
    posted = _posted_date(posting)

    for phrase in _DEADLINE_PHRASE_RE.finditer(text):
        window = text[phrase.end(): phrase.end() + MAX_GAP_CHARS + 30]
        # Stay inside the same sentence: "...innan sista ansökningsdag. Så vänta" must not reach later dates.
        window = re.split(r"[!?]|\.\s", window)[0]
        match = _DATE_RE.search(window)
        if match and match.start() <= MAX_GAP_CHARS:
            found = _date_from_match(match, posted)
            if found:
                return found.isoformat()
    return None


def _deadline(posting: dict) -> str | None:
    value = posting.get("validThrough")
    if isinstance(value, str) and re.match(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value[:10]).isoformat()  # rejects impossible dates
        except ValueError:
            pass
    return _deadline_from_text(posting)


def extract_job_info(html: str) -> dict:
    """Read company, role, location and deadline. Missing values are None."""
    result = {"company": None, "role": None, "location": None, "deadline": None}
    collector = _JsonLdCollector()
    try:
        collector.feed(html)
    except Exception:  # HTMLParser can choke on badly broken markup; treat as "nothing found"
        return result

    for block in collector.blocks:
        try:
            posting = _find_job_posting(json.loads(block))
        except ValueError:  # invalid JSON in this block: ignore it
            continue
        if posting:
            return {
                "company": _company(posting),
                "role": _clean(posting.get("title")),
                "location": _location(posting),
                "deadline": _deadline(posting),
            }
    return result


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def fetch_job_info(url: str) -> dict:
    """Never raises for expected problems. Always returns the four fields plus a message."""
    empty = {"company": None, "role": None, "location": None, "deadline": None}
    try:
        info = extract_job_info(download_html(url))
    except (JobFetchError, OSError, ValueError, http.client.HTTPException) as error:
        # The real reason is deliberately NOT sent to the user (it could reveal
        # details about our network). It goes to the server log instead, so
        # the developer can diagnose it. Only the hostname is logged.
        host = urlsplit(url.strip()).hostname if isinstance(url, str) else None
        logger.warning("Job info fetch failed for host=%s: %s: %s", host, type(error).__name__, error)
        return {**empty, "message": GENERIC_FAILURE}

    message = None if any(info.values()) else NOTHING_FOUND
    if message:
        logger.info("No JobPosting metadata found for host=%s", urlsplit(url.strip()).hostname)
    return {**info, "message": message}
