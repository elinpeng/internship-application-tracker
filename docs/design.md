# Technical Design: Internship Application Tracker

## 1. Architecture

One container runs one FastAPI process. It serves the JSON API and the static web UI, and stores data in a SQLite file on a mounted volume.

```
Browser (HTML/CSS/JS)
      |  fetch() JSON over HTTP
      v
+------------------ FastAPI app (uvicorn) ------------------+
|  routers/applications.py   HTTP layer: paths, status codes |
|          |                                                 |
|  schemas.py                Pydantic: validation, JSON shape|
|          |                                                 |
|  repository.py             SQL queries (sqlite3)           |
|          |                                                 |
|  database.py               connection + table creation     |
+-----------------------------|------------------------------+
                              v
                     SQLite file (DATABASE_PATH)
```

Deployment path:

```
git push -> GitHub Actions (test, build image) -> Amazon ECR
                                                      |
                              Kubernetes (Deployment + PVC + Service) on AWS
```

## 2. Project Structure

```
internship-application-tracker/
  app/
    main.py              creates the FastAPI app, mounts static files, /health
    config.py            reads DATABASE_PATH from environment
    database.py          get_connection(), init_db()
    schemas.py           Pydantic models and the Status enum
    repository.py        create/get/list/update/delete functions
    routers/
      applications.py    API endpoints
      job_info.py        POST /api/job-info (added in Phase 5b)
    job_fetcher.py       URL validation, SSRF checks, fetching, metadata extraction (Phase 5b)
    static/
      index.html
      styles.css
      app.js
  tests/
    conftest.py          temp database + TestClient fixture
    test_applications.py the 10 tests
    test_job_fetcher.py  unit tests for the URL feature (Phase 5b, no real network)
  k8s/                   deployment.yaml, service.yaml, pvc.yaml, configmap.yaml
  .github/workflows/ci.yml
  Dockerfile
  .dockerignore
  requirements.txt
  requirements-dev.txt   adds pytest and httpx
  README.md
  docs/
```

## 3. Data Model

Table `applications`:

| Column | Type | Notes |
|--------|------|-------|
| id | INTEGER PRIMARY KEY AUTOINCREMENT | |
| company | TEXT NOT NULL | |
| role | TEXT NOT NULL | |
| status | TEXT NOT NULL DEFAULT 'wishlist' | CHECK constraint on allowed values |
| deadline | TEXT NULL | ISO date `YYYY-MM-DD` |
| location | TEXT NULL | |
| job_url | TEXT NULL | |
| notes | TEXT NULL | |
| created_at | TEXT NOT NULL | UTC ISO timestamp |
| updated_at | TEXT NOT NULL | UTC ISO timestamp |

`days_until_deadline` is computed when building the response and is not stored. It would be stale the next day if stored.

## 4. Pydantic Schemas

- `Status` (str Enum): wishlist, applied, interview, offer, rejected, withdrawn.
- `ApplicationCreate`: company, role, status (default wishlist), deadline, location, job_url, notes. Strings are stripped and length-limited.
- `ApplicationUpdate`: same fields, all optional. Only fields the client sent are applied (`model_dump(exclude_unset=True)`).
- `ApplicationOut`: all columns plus `days_until_deadline`.

## 5. API Details

Errors use FastAPI's default JSON format: `{"detail": ...}`. 422 for validation, 404 for not found.

List query params:
- `status`: one `Status` value.
- `search`: matches company or role, case-insensitive.
- `due_within_days`: integer >= 0. Includes deadlines from today through today+N, excluding rows without a deadline.
- `sort`: `deadline` or `created` (default `created`, newest first).

Routes live under `/api` so that `/` can serve the UI without path conflicts.

## 6. Key Technical Decisions (interview talking points)

| Decision | Why | Trade-off |
|----------|-----|-----------|
| FastAPI | Pydantic validation, automatic OpenAPI docs, type hints, fast. | Younger ecosystem than Flask/Django. |
| Standard `sqlite3`, no ORM | Fewer dependencies, SQL is visible and explainable. Parameterized queries prevent SQL injection. | More hand-written SQL. An ORM like SQLAlchemy would help once the schema grows. |
| Synchronous endpoints (`def`, not `async def`) | `sqlite3` is blocking. FastAPI runs `def` endpoints in a thread pool, so the event loop is not blocked. | Lower ceiling than async drivers, which is fine for this scale. |
| Connection per request via a FastAPI dependency | SQLite connections should not be shared across threads. Dependency opens and closes it reliably. | Slight overhead, negligible for SQLite. |
| Repository layer | Routes contain no SQL, so each layer is testable and replaceable. | One extra file. |
| PATCH instead of PUT | Clients change only what they need, for example just the status. | Clients must understand partial updates. |
| Dates stored as ISO text | SQLite has no date type. ISO strings sort correctly. | Parsing happens in Python. |
| `Status` enum plus DB CHECK | Validation at the API boundary, and a second guard in the database. | Adding a status needs a schema change. |
| Static UI served by FastAPI | One image, one deployment, no CORS setup. | Not the pattern for large frontends. |
| `DATABASE_PATH` env var | Same image works locally, in tests (temp file) and in Kubernetes (mounted volume). Follows the twelve-factor config principle. | |
| SQLite in Kubernetes: 1 replica + PVC, `Recreate` strategy | A deliberate fit for this project's storage model: one SQLite file on one ReadWriteOnce volume, so only one Pod may write to it. This is a choice for this setup, not a general limit of SQLite. | No horizontal scaling. Postgres (RDS) is the documented upgrade path. |
| Tests use a temp DB per test | Tests are isolated and order-independent. Overriding the `DATABASE_PATH` setting keeps production code unchanged. | |

## 7. Frontend Design
(The job information feature is described in section 13.)

Single page, no build step.
- `app.js` has small functions: `loadApplications()`, `renderTable()`, `submitForm()`, `changeStatus()`, `deleteApplication()`.
- State is a plain array plus current filter values. Every change calls the API, then re-renders.
- Use `textContent`, not `innerHTML`, for user-provided text. This prevents XSS.
- Deadline badge: red if overdue, amber if within 7 days, neutral otherwise (open statuses only).

## 8. Docker

- Base: `python:3.12-slim`.
- Copy `requirements.txt` first so dependency layer is cached.
- Non-root user. `DATABASE_PATH=/data/applications.db`, with `/data` as a volume.
- `HEALTHCHECK` calls `/health`.
- Command: `uvicorn app.main:app --host 0.0.0.0 --port 8000`.

## 9. Kubernetes

- `Deployment`: 1 replica, `strategy: Recreate`, probes on `/health`, resource requests/limits, volume mounted at `/data`.
- `PersistentVolumeClaim`: 1Gi, ReadWriteOnce.
- `ConfigMap`: `DATABASE_PATH`.
- `Service`: exposes port 80 to container port 8000. Type depends on the AWS option chosen.
- Local testing first with minikube or kind, before AWS.

## 10. CI/CD (GitHub Actions)

`ci.yml`:
1. Triggers: push and pull_request.
2. Job `test`: set up Python 3.12, install dev requirements, run `pytest`.
3. Job `build-and-push` (main branch only, needs `test`): build Docker image, push to Amazon ECR.
4. Authentication to AWS via GitHub OIDC role, not long-lived access keys.
5. Deployment step (`kubectl set image`) is added in the AWS phase.

## 11. AWS Hosting Options

| Option | Cost | Effort | Fit |
|--------|------|--------|-----|
| A. EC2 instance running k3s (lightweight Kubernetes) + ECR | About $22/month for `t3.small` (see `docs/aws-deployment.md`) | Medium | Real Kubernetes, affordable for a portfolio. **Chosen.** Access is through an SSM tunnel, with no inbound ports. |
| B. Amazon EKS | The control plane alone is roughly $70+/month, plus nodes | Higher | Most "production-like". Pricey for a portfolio piece. |
| C. ECS Fargate | Low-medium | Medium | Not Kubernetes, so it does not match the CV claim. |

Final choice is made in the AWS phase. Verify current pricing then. Remember to stop or delete resources after demos to avoid charges.

## 12. Security Notes
(See section 13 for the URL fetching feature.)

- Parameterized SQL only.
- Input validated by Pydantic at the boundary.
- Safe DOM rendering in the UI.
- Non-root container.
- No credentials in the repo. GitHub secrets and OIDC for CI.
- No authentication in v1. The README must say the app is not meant to be exposed with sensitive data until auth is added.

## 13. Job Information Retrieval (added after Phase 3, built in Phase 5b)

### What it does
The user pastes a job link, clicks "Fetch job information", and the form is pre-filled with company, role, location and deadline when the page publishes them. It is a convenience only. Manual entry always works.

### Flow
```
Browser: click "Fetch"
   -> POST /api/job-info {"url": "..."}
      routers/job_info.py      Pydantic checks the request body
      job_fetcher.fetch_job_info(url)
         1. validate URL         (scheme, host, no credentials, length)
         2. resolve host, refuse non-public IPs   (SSRF)
         3. GET with 5 s timeout, 1 MB cap, honest User-Agent
            redirects handled manually, each hop re-checked (max 3)
         4. accept text/html only
         5. extract JobPosting metadata
         6. return the four fields, each str or None
   <- 200 {"company": "...", "role": null, "location": "...", "deadline": null, "message": null}
Browser: fills only empty form fields, shows message if any
```

### Response contract
- `200` with the four fields and `message`.
  - Partial success: some fields `null`, `message` is `null`. No error shown.
  - Total failure (blocked, timeout, unsafe address, not HTML, no metadata at all): all fields `null`, `message` has one short generic sentence.
- `422` only if the request body is malformed (missing url, not a string, too long). Pydantic handles this.
- A fetch failure is not an HTTP error, because from the user's point of view the app worked and the website simply gave nothing. This keeps the frontend logic simple.
- The endpoint never writes to the database. Saving still goes through `POST /api/applications`.

### Extraction: simple and non-guessing
Only one source is used: the schema.org `JobPosting` JSON-LD block (`<script type="application/ld+json">`). Many job pages publish it for Google Jobs.

| Field | Source in JobPosting | Notes |
|-------|---------------------|-------|
| company | `hiringOrganization.name` | Not taken from `<title>` or `og:site_name`, which often name the job board instead. |
| role | `title` | |
| location | `jobLocation.address` parts (`addressLocality`, `addressRegion`, `addressCountry`) joined with commas. `"Remote"` only if `jobLocationType` is `TELECOMMUTE`. | |
| deadline | `validThrough`, date part only | Parsed as a real date. If it does not parse, it stays empty. Note that `validThrough` is when the posting expires, which usually but not always equals the application deadline. The user can edit it. |

Implementation uses the standard library only: `html.parser.HTMLParser` to collect the JSON-LD script text, and `json` to parse it. It handles a single object, a list, or an `@graph` wrapper. Any parsing problem for one field leaves that field `None`.

Every extracted value is trimmed and length-limited. Values go through the same Pydantic limits as manual input when the user saves.

### SSRF protection (Server-Side Request Forgery)
Risk: the server makes a request to a user-supplied address. An attacker could point it at `http://localhost`, an internal service, or the AWS metadata service `http://169.254.169.254` to steal credentials.

Defence layers:
1. Allow only `http`/`https` schemes. No `file:`, `ftp:`, etc.
2. Reject URLs with embedded credentials.
3. Resolve the hostname with `socket.getaddrinfo`. Use Python's `ipaddress` module and refuse the request unless every resolved address has `is_global` true. This covers loopback, private, link-local, reserved and unspecified ranges, for IPv4 and IPv6.
4. Handle redirects manually and repeat steps 1-3 on each target. Automatic redirects are disabled, because a public site could redirect to an internal address.
5. Timeout, size cap and content-type check limit resource abuse.
6. Generic client error messages.

DNS rebinding (closed in Phase 9): a hostile DNS server could answer with a public address during our check and a private one when the HTTP client resolves the name again. The code now resolves the hostname once, checks the address, and connects to that exact IP (`_PinnedHTTPConnection` and `_PinnedHTTPSConnection` in `job_fetcher.py`). The real hostname is still sent as the `Host` header and used for TLS (SNI and certificate check). `http.client` replaced `urllib` for this reason. A test proves that no second lookup happens.

Defence in depth on AWS: the EC2 instance requires IMDSv2 with hop limit 1, so containers cannot reach the metadata service, and the Pod has no IAM permissions of its own. An optional Kubernetes NetworkPolicy blocking egress to private ranges is not used, to keep the setup simple.

### Respecting websites
- One request per button click, made by the user's action. No crawling, no scheduling.
- Honest `User-Agent` such as `InternshipTracker/1.0 (personal project)`. No browser impersonation.
- A 401, 403, 429 or captcha page is treated as "blocked": we give up and show the informational message. No retries, no alternative routes.
- No JavaScript execution, so single-page apps that load data dynamically will return nothing. That is accepted.
- robots.txt is not checked. This is a single user-initiated page load, similar to a link preview, not automated crawling. This is a deliberate, documented choice.

### Library choice
`urllib.request` from the standard library, with a custom handler that disables automatic redirects. No `requests`/`httpx` in runtime dependencies, no BeautifulSoup. Trade-off: slightly more manual code than `requests`, but full control over redirects.

One small runtime dependency was added: `certifi`, a bundle of trusted root certificates. Python installed from python.org on macOS has no usable system certificates, so every HTTPS fetch failed with `CERTIFICATE_VERIFY_FAILED`. Certificate and hostname verification stay enabled; only the source of trusted roots changed. This also makes behavior identical on a laptop, in Docker and in Kubernetes.

### Diagnosing failures
The reason for a failed fetch is written to the server log (hostname only, never the full URL or query string) and is not returned to the browser. Look for `Job info fetch failed for host=...` lines in the uvicorn output.

### Known limits found while testing real sites
- Support varies by page, even within one site: some job posting pages publish `JobPosting` metadata and fill in correctly, while others render their job data with JavaScript and contain none in the HTML. Reading those would need browser automation, which is out of scope.
- Some sites answer automated requests with 403. This is respected and not worked around.
- Only individual job pages work, not list or home pages.
- No meta-tag fallback: `og:title`, `<title>` and `og:site_name` do not state company, role, location or deadline explicitly. On job boards they name the board, and on career sites they often hold generic text such as "Careers at <Company>". Using them would mean guessing.

### Frontend
- URL input (also saved as `job_url`) and a "Fetch job information" button in the add form.
- Button is disabled while the request runs ("Fetching...").
- Result handling: for each of the four fields, if the form field is empty and a value came back, fill it. Show `message` in a small status line if present. Use `textContent`.
- Any network failure in `fetch()` also shows the same generic message. The form is never blocked.

### Decision table additions
| Decision | Why | Trade-off |
|----------|-----|-----------|
| JSON-LD `JobPosting` only | Explicit structured data means no guessing. Easy to explain and test. | Many sites do not publish it, so results are often partial or empty. |
| Standard-library HTTP and HTML parsing | No new dependencies, matches "keep it simple". | More manual code. |
| Failure returns 200 with a message | The UI treats "no data" as a normal outcome. | Clients must read the body, not only the status code. |
| POST with URL in body | URLs stay out of query strings and access logs. | Slightly less cacheable, irrelevant here. |
| Fill empty fields only | Never destroys what the user typed. | Re-fetching does not refresh a field the user already filled. |
