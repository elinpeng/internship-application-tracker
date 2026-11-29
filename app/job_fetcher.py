"""Fetch a job posting page and read basic details from its public metadata.

Only the Python standard library is used. The module has three parts:

1. URL safety     validate_url() and ensure_public_host()  (SSRF protection)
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
import urllib.error
import urllib.request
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


def ensure_public_host(hostname: str) -> None:
    """Resolve the hostname and refuse unless EVERY address is public."""
    try:
        results = socket.getaddrinfo(hostname, None)
    except socket.gaierror as error:
        raise FetchFailed("host could not be resolved") from error
    addresses = {item[4][0] for item in results}
    if not addresses or not all(is_public_address(a) for a in addresses):
        raise UnsafeURLError("address is not public")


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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Stop urllib from following redirects itself, so we can check each target."""

    def redirect_request(self, *args, **kwargs):
        return None


def _ssl_context() -> ssl.SSLContext:
    """TLS settings: certificates AND hostnames are always verified.

    The trusted root certificates come from the certifi package instead of the
    operating system. Python from python.org on macOS ships without usable
    system certificates, which made every HTTPS request fail with
    CERTIFICATE_VERIFY_FAILED. Using certifi makes the app behave the same on
    a laptop, in Docker and in Kubernetes. Verification is NOT disabled.
    """
    return ssl.create_default_context(cafile=certifi.where())


# ProxyHandler({}) ignores proxy environment variables, so nothing can route
# around our address checks. No cookie handler is installed: no cookies are sent.
_opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    _NoRedirect,
    urllib.request.HTTPSHandler(context=_ssl_context()),
)


def _open_once(url: str) -> RawResponse:
    """Make exactly one HTTP request. Network details live here so tests can replace it."""
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
    )
    try:
        response = _opener.open(request, timeout=TIMEOUT_SECONDS)
    except urllib.error.HTTPError as error:  # 3xx/4xx/5xx arrive here because redirects are disabled
        return RawResponse(status=error.code, location=error.headers.get("Location"))

    with response:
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


def download_html(url: str) -> str:
    """Download a page as text, checking every address along the redirect chain."""
    current = url.strip()
    for _ in range(MAX_REDIRECTS + 1):
        ensure_public_host(validate_url(current))  # runs again for every redirect target
        raw = _open_once(current)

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


def _deadline(posting: dict) -> str | None:
    value = posting.get("validThrough")
    if not isinstance(value, str) or not re.match(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()  # rejects impossible dates
    except ValueError:
        return None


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
