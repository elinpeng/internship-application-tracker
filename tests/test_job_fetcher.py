"""Unit tests for the job URL feature (app/job_fetcher.py).

These are separate from the 10 API tests in test_applications.py. None of them
use the real network: HTTP is replaced with a fake, and DNS with a stub.
"""
import json
import socket

import pytest

from app import job_fetcher
from app.job_fetcher import (
    GENERIC_FAILURE,
    NOTHING_FOUND,
    RawResponse,
    UnsafeURLError,
    extract_job_info,
    fetch_job_info,
    is_public_address,
    validate_url,
)


def page(posting: dict | list) -> str:
    """Build a minimal HTML page containing JSON-LD."""
    return f'<html><head><script type="application/ld+json">{json.dumps(posting)}</script></head></html>'


FULL_POSTING = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    "title": "Backend Intern",
    "hiringOrganization": {"@type": "Organization", "name": "Acme"},
    "jobLocation": {"address": {"addressLocality": "Berlin", "addressRegion": "BE", "addressCountry": "DE"}},
    "validThrough": "2026-03-01T00:00:00",
}


# --- URL validation ---------------------------------------------------------

@pytest.mark.parametrize("url", [
    "ftp://example.com/job", "file:///etc/passwd", "javascript:alert(1)",
    "https://user:pass@example.com/job", "https:///nohost", "not a url", "",
    "http://example.com:notaport/", "https://example.com/" + "a" * 2100,
])
def test_validate_url_rejects_bad_urls(url):
    with pytest.raises(UnsafeURLError):
        validate_url(url)


def test_validate_url_accepts_https():
    assert validate_url("https://example.com/jobs/1") == "example.com"


# --- SSRF protection --------------------------------------------------------

@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.1", "172.16.5.4", "192.168.1.1", "169.254.169.254",
    "0.0.0.0", "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1",
])
def test_non_public_addresses_are_rejected(address):
    assert is_public_address(address) is False


def test_public_address_is_accepted():
    assert is_public_address("8.8.8.8") is True


def fake_dns(monkeypatch, *addresses):
    results = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 0)) for a in addresses]
    monkeypatch.setattr(job_fetcher.socket, "getaddrinfo", lambda *args, **kwargs: results)


def test_host_resolving_to_private_address_is_refused(monkeypatch):
    fake_dns(monkeypatch, "10.0.0.5")
    with pytest.raises(UnsafeURLError):
        job_fetcher.resolve_public_address("internal.example.com")


def test_host_with_one_private_address_among_public_ones_is_refused(monkeypatch):
    fake_dns(monkeypatch, "8.8.8.8", "127.0.0.1")
    with pytest.raises(UnsafeURLError):
        job_fetcher.resolve_public_address("mixed.example.com")


@pytest.mark.parametrize("url", [
    "http://localhost/", "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/",
    "http://10.0.0.1/", "http://[::1]/", "http://2130706433/",  # 2130706433 is 127.0.0.1 in disguise
])
def test_fetch_never_sends_a_request_to_unsafe_addresses(monkeypatch, url):
    def must_not_be_called(_url, _ip):
        raise AssertionError("an HTTP request was made to an unsafe address")

    monkeypatch.setattr(job_fetcher, "_open_once", must_not_be_called)

    result = fetch_job_info(url)

    assert result["message"] == GENERIC_FAILURE
    assert result["company"] is None


def test_redirect_to_private_address_is_blocked(monkeypatch):
    real_getaddrinfo = socket.getaddrinfo

    def dns(host, *args, **kwargs):
        if host == "example.com":  # the first site looks public
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 0))]
        return real_getaddrinfo(host, *args, **kwargs)  # IP literals resolve to themselves

    requested = []

    def fake_open(url, ip):
        requested.append(url)
        return RawResponse(status=302, location="http://127.0.0.1/admin")

    monkeypatch.setattr(job_fetcher.socket, "getaddrinfo", dns)
    monkeypatch.setattr(job_fetcher, "_open_once", fake_open)

    result = fetch_job_info("http://example.com/job")

    assert result["message"] == GENERIC_FAILURE
    assert requested == ["http://example.com/job"]  # the redirect target was never requested


def test_too_many_redirects_gives_up(monkeypatch):
    fake_dns(monkeypatch, "8.8.8.8")
    monkeypatch.setattr(job_fetcher, "_open_once", lambda url, ip: RawResponse(status=301, location="/again"))

    assert fetch_job_info("https://example.com/")["message"] == GENERIC_FAILURE


# --- Download handling ------------------------------------------------------

def serve(monkeypatch, response: RawResponse):
    fake_dns(monkeypatch, "8.8.8.8")
    monkeypatch.setattr(job_fetcher, "_open_once", lambda url, ip: response)


def html_response(body: str) -> RawResponse:
    return RawResponse(status=200, content_type="text/html", charset="utf-8", body=body.encode())


@pytest.mark.parametrize("status", [401, 403, 429, 500, 404])
def test_blocked_or_failing_site_gives_generic_message(monkeypatch, status):
    serve(monkeypatch, RawResponse(status=status))
    result = fetch_job_info("https://example.com/job")
    assert result == {"company": None, "role": None, "location": None, "deadline": None,
                      "message": GENERIC_FAILURE}


def test_non_html_response_is_rejected(monkeypatch):
    serve(monkeypatch, RawResponse(status=200, content_type="application/pdf", body=b"%PDF"))
    assert fetch_job_info("https://example.com/job.pdf")["message"] == GENERIC_FAILURE


def test_network_error_gives_generic_message(monkeypatch):
    fake_dns(monkeypatch, "8.8.8.8")

    def timeout(_url, _ip):
        raise TimeoutError("timed out")

    monkeypatch.setattr(job_fetcher, "_open_once", timeout)
    assert fetch_job_info("https://example.com/job")["message"] == GENERIC_FAILURE


def test_successful_fetch_returns_all_four_fields(monkeypatch):
    serve(monkeypatch, html_response(page(FULL_POSTING)))

    assert fetch_job_info("https://example.com/job") == {
        "company": "Acme", "role": "Backend Intern", "location": "Berlin, BE, DE",
        "deadline": "2026-03-01", "message": None,
    }


# --- Extraction: never guess ------------------------------------------------

def test_missing_fields_stay_empty_without_a_message(monkeypatch):
    serve(monkeypatch, html_response(page({"@type": "JobPosting", "title": "Data Intern"})))

    result = fetch_job_info("https://example.com/job")

    assert result["role"] == "Data Intern"
    assert result["company"] is None and result["location"] is None and result["deadline"] is None
    assert result["message"] is None  # partial success: no error shown


def test_page_without_structured_data_returns_nothing(monkeypatch):
    html = ('<html><head><title>Backend Intern at Acme | JobBoard</title>'
            '<meta property="og:site_name" content="JobBoard"></head></html>')
    serve(monkeypatch, html_response(html))

    result = fetch_job_info("https://example.com/job")

    assert result["company"] is None and result["role"] is None  # <title> and og tags are not guessed from
    assert result["message"] == NOTHING_FOUND


def test_extracts_from_graph_and_list_wrappers():
    in_graph = {"@context": "https://schema.org", "@graph": [{"@type": "WebSite"}, FULL_POSTING]}
    in_list = [{"@type": "Organization"}, FULL_POSTING]

    assert extract_job_info(page(in_graph))["company"] == "Acme"
    assert extract_job_info(page(in_list))["role"] == "Backend Intern"


def test_invalid_or_impossible_deadline_is_ignored():
    for bad in ["soon", "2026-13-45", "", None, 20260301]:
        posting = {**FULL_POSTING, "validThrough": bad}
        assert extract_job_info(page(posting))["deadline"] is None


def test_remote_is_used_only_when_declared():
    remote = {"@type": "JobPosting", "title": "X", "jobLocationType": "TELECOMMUTE"}
    plain = {"@type": "JobPosting", "title": "X"}

    assert extract_job_info(page(remote))["location"] == "Remote"
    assert extract_job_info(page(plain))["location"] is None


def test_malformed_json_and_overlong_values_are_ignored():
    broken = '<script type="application/ld+json">{not json</script>'
    too_long = {**FULL_POSTING, "title": "x" * 101}

    assert extract_job_info(broken) == {"company": None, "role": None, "location": None, "deadline": None}
    assert extract_job_info(page(too_long))["role"] is None  # dropped, not cut short
    assert extract_job_info(page(too_long))["company"] == "Acme"


def test_html_entities_and_whitespace_are_cleaned():
    posting = {**FULL_POSTING, "title": "  R&amp;D \n Intern  "}
    assert extract_job_info(page(posting))["role"] == "R&D Intern"


def test_duplicate_location_parts_are_collapsed():
    posting = {"@type": "JobPosting", "title": "X", "jobLocation": {
        "address": {"addressLocality": "Göteborg", "addressRegion": "Göteborg", "addressCountry": "SE"}}}
    assert extract_job_info(page(posting))["location"] == "Göteborg, SE"


def test_job_location_list_uses_first_location():
    posting = {"@type": "JobPosting", "title": "X", "jobLocation": [
        {"address": {"addressLocality": "Farsta", "addressCountry": "SE"}},
        {"address": {"addressLocality": "Lund"}}]}
    assert extract_job_info(page(posting))["location"] == "Farsta, SE"


def test_tls_certificate_and_hostname_checks_stay_enabled():
    import ssl

    context = job_fetcher._ssl_context()

    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.cert_store_stats()["x509_ca"] > 0  # trusted root certificates are loaded


def test_failure_reason_is_logged_but_not_returned(monkeypatch, caplog):
    fake_dns(monkeypatch, "8.8.8.8")
    monkeypatch.setattr(job_fetcher, "_open_once", lambda url, ip: RawResponse(status=403))

    with caplog.at_level("WARNING", logger="app.job_fetcher"):
        result = fetch_job_info("https://example.com/secret/path?token=abc")

    assert result["message"] == GENERIC_FAILURE
    assert "403" not in result["message"]
    assert "FetchBlocked" in caplog.text and "example.com" in caplog.text
    assert "token=abc" not in caplog.text  # only the hostname is logged


# --- Deadline fallback: explicit phrases in the description -----------------

def deadline_from_description(description: str, posted: str | None = "2026-11-27T09:47:18+01:00", **extra):
    posting = {"@type": "JobPosting", "title": "X", "description": description, **extra}
    if posted:
        posting["datePosted"] = posted
    return extract_job_info(page(posting))["deadline"]


@pytest.mark.parametrize("description, expected", [
    ("<p>Sista ansökningsdagen är den 30 november.</p>", "2026-11-30"),  # year from datePosted
    ("<p>Sista ansökningsdag: 30 november 2026</p>", "2026-11-30"),
    ("<p>Sista ansökningsdagen är den<strong> 2026-12-20.</strong></p>", "2026-12-20"),
    ("<p>Sista ansökningsdatum: 30:e november</p>", "2026-11-30"),
    ("<p>Ansök senast den 5 januari</p>", "2027-01-05"),  # rolls into next year after datePosted
    ("<p>Application deadline: December 15, 2026</p>", "2026-12-15"),
    ("<p>Closing date is 15th of December 2026.</p>", "2026-12-15"),
    ("<p>Apply by December 15</p>", "2026-12-15"),
    ("<p>Tjänsten kan tillsättas innan sista ansökningsdag. Så vänta inte! Sista ansökningsdagen är 2026-12-20.</p>",
     "2026-12-20"),  # first phrase has no date in its own sentence, the second does
])
def test_deadline_is_read_from_explicit_phrase(description, expected):
    assert deadline_from_description(description) == expected


@pytest.mark.parametrize("description, posted", [
    ("<p>Sista ansökningsdagen är den 30 november.</p>", None),  # no year and no datePosted: no guessing
    ("<p>Sista ansökningsdagen är den 31 november 2026.</p>", "2026-11-27"),  # impossible date
    ("<p>Sista ansökningsdagen är den 20 november.</p>", "2026-11-27"),  # would be a year away: ambiguous
    ("<p>Tjänsten startar den 1 december 2026.</p>", "2026-11-27"),  # a date, but not a deadline
    ("<p>Intervjuer sker 15 december. Sista ansökningsdag meddelas senare.</p>", "2026-11-27"),
    ("<p>Sista ansökningsdagen är snart.</p>", "2026-11-27"),
])
def test_deadline_is_left_empty_when_not_reliable(description, posted):
    assert deadline_from_description(description, posted=posted) is None


def test_valid_through_wins_over_description_text():
    result = deadline_from_description("<p>Sista ansökningsdagen är 2026-12-20.</p>", validThrough="2027-01-10T00:00:00Z")
    assert result == "2027-01-10"


def test_deadline_phrases_outside_the_job_description_are_ignored():
    html = ('<html><body><p>Sista ansökningsdagen är 2026-12-20.</p>'
            + page({"@type": "JobPosting", "title": "X", "description": "<p>No dates here</p>"}) + "</body></html>")
    assert extract_job_info(html)["deadline"] is None


# --- DNS rebinding protection: connect to the checked address ---------------

def test_connection_goes_to_the_validated_ip_without_a_second_dns_lookup(monkeypatch):
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        seen_host = None

        def do_GET(self):
            Handler.seen_host = self.headers["Host"]
            body = b"<html>hello</html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    real_getaddrinfo = socket.getaddrinfo

    def no_hostname_lookups(host, *args, **kwargs):
        if host == "rebind.invalid":
            raise AssertionError("the hostname was looked up again while connecting")
        return real_getaddrinfo(host, *args, **kwargs)  # an IP literal is only parsed, not looked up

    monkeypatch.setattr(job_fetcher.socket, "getaddrinfo", no_hostname_lookups)
    try:
        # "rebind.invalid" cannot be resolved by any DNS server. The request only
        # works because _open_once connects straight to the IP it was given.
        raw = job_fetcher._open_once(f"http://rebind.invalid:{server.server_port}/job?x=1", "127.0.0.1")
    finally:
        server.shutdown()

    assert raw.status == 200 and raw.body == b"<html>hello</html>"
    assert Handler.seen_host == f"rebind.invalid:{server.server_port}"  # the real hostname is still sent


def test_dns_answer_is_used_once_per_hop(monkeypatch):
    """The address that passed the safety check is the one that gets connected to."""
    answers = iter([("8.8.8.8",), ("127.0.0.1",)])  # a rebinding server: public first, private second

    def rebinding_dns(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers)[0], 0))]

    used = []
    monkeypatch.setattr(job_fetcher.socket, "getaddrinfo", rebinding_dns)
    monkeypatch.setattr(job_fetcher, "_open_once", lambda url, ip: used.append(ip) or html_response("<html></html>"))

    fetch_job_info("https://rebind.example.com/job")

    assert used == ["8.8.8.8"]  # the second (private) answer was never even requested
