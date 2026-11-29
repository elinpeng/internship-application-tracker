# Requirements: Internship Application Tracker

## 1. Purpose

A web app that helps students track internship applications: where they applied, the current status, and upcoming deadlines.

## 2. Users

One user type: a student managing their own applications. Authentication is out of scope (see section 6).

## 3. Functional Requirements

### FR-1 Manage applications (CRUD)
| ID | Requirement |
|----|-------------|
| FR-1.1 | The user can create an application with: company, role, status, deadline (optional), location (optional), job URL (optional), notes (optional). |
| FR-1.2 | The user can list all applications. |
| FR-1.3 | The user can retrieve one application by id. |
| FR-1.4 | The user can update any subset of fields of an application. |
| FR-1.5 | The user can delete an application. |
| FR-1.6 | The system sets `id`, `created_at` and `updated_at` automatically. |

### FR-2 Status tracking
| ID | Requirement |
|----|-------------|
| FR-2.1 | Status is one of: `wishlist`, `applied`, `interview`, `offer`, `rejected`, `withdrawn`. |
| FR-2.2 | New applications default to `wishlist` if no status is given. |
| FR-2.3 | The user can change status without resending other fields. |

### FR-3 Filtering and sorting
| ID | Requirement |
|----|-------------|
| FR-3.1 | The list can be filtered by status. |
| FR-3.2 | The list can be searched by company or role (case-insensitive substring). |
| FR-3.3 | The list can be filtered to applications whose deadline is within the next N days. |
| FR-3.4 | The list can be sorted by deadline (soonest first). Applications without a deadline appear last. |

### FR-4 Deadline management
| ID | Requirement |
|----|-------------|
| FR-4.1 | Each application response includes `days_until_deadline` (negative if past, null if no deadline). |
| FR-4.2 | The UI highlights overdue deadlines, and deadlines within 7 days. |
| FR-4.3 | Overdue is only meaningful for open applications (`wishlist`, `applied`, `interview`). Closed ones (`offer`, `rejected`, `withdrawn`) are never highlighted. |

### FR-5 Validation and errors
| ID | Requirement |
|----|-------------|
| FR-5.1 | `company` and `role` are required, 1-100 characters after trimming whitespace. |
| FR-5.2 | `status` must be one of the allowed values. |
| FR-5.3 | `deadline` must be a valid ISO date (`YYYY-MM-DD`). |
| FR-5.4 | `job_url` must be a valid http/https URL. |
| FR-5.5 | `notes` is at most 2000 characters. |
| FR-5.6 | Invalid input returns HTTP 422 with a JSON error body. |
| FR-5.7 | An unknown id returns HTTP 404 with a JSON error body. |

### FR-6 Web interface
| ID | Requirement |
|----|-------------|
| FR-6.1 | Served by the same FastAPI app. No separate frontend server. |
| FR-6.2 | Built with HTML, CSS and vanilla JavaScript only (`fetch` API, no frameworks or build step). |
| FR-6.3 | Shows applications in a table with status badges and deadline info. |
| FR-6.4 | Has a form to add and edit applications. |
| FR-6.5 | Has controls to filter by status, search, and sort by deadline. |
| FR-6.6 | Status can be changed inline from the list. |
| FR-6.7 | Delete asks for confirmation. |
| FR-6.8 | Shows API validation errors to the user. |

### FR-7 Persistence
| ID | Requirement |
|----|-------------|
| FR-7.1 | Data is stored in SQLite and survives restarts. |
| FR-7.2 | Database file location is configurable via the `DATABASE_PATH` environment variable. |
| FR-7.3 | The table is created automatically on startup if missing. |

### FR-8 Job information retrieval from a URL (added after Phase 3)
The user can paste a job posting link while adding an application and click "Fetch job information". The app tries to read the posting's public metadata and pre-fills the form.

| ID | Requirement |
|----|-------------|
| FR-8.1 | The add form has a job URL field and a "Fetch job information" button. |
| FR-8.2 | Only four values are retrieved: company name, job position (role), location, application deadline. Nothing else is read or stored. |
| FR-8.3 | Retrieved values fill the matching form fields. Fields the user has already typed into are not overwritten. All fields stay editable. |
| FR-8.4 | A value that cannot be found leaves its field empty. No error is shown for individual missing values. |
| FR-8.5 | Missing values are never guessed, inferred or invented. A value is only used if the page states it explicitly in structured metadata (see design section 13). |
| FR-8.6 | If the whole retrieval fails (site blocks access, timeout, not an HTML page, network error, unsafe address), the UI shows one short informational message, for example "Couldn't retrieve job details automatically. Please enter them manually." The form stays usable. |
| FR-8.7 | Manual entry is always available. The URL is optional, and the application can be saved with or without fetching. |
| FR-8.8 | Fetching is only started by the user clicking the button. It never runs on page load or on save. |
| FR-8.9 | The service does not bypass website restrictions: no spoofed browser headers, no retries after 401/403/429, no login, no CAPTCHA handling, no JavaScript rendering. |

**Security requirements for FR-8**

| ID | Requirement |
|----|-------------|
| SEC-1 | URL validation: only `http` and `https`, a hostname is required, no embedded credentials (`user:pass@`), maximum 2048 characters. |
| SEC-2 | SSRF protection: the hostname is resolved and the request is refused if any resolved address is not a public internet address (loopback, private ranges, link-local such as `169.254.169.254`, multicast, reserved, unspecified). |
| SEC-3 | Redirects are followed manually (at most 3). Every redirect target goes through SEC-1 and SEC-2 again. |
| SEC-4 | Request timeout of 5 seconds. |
| SEC-5 | Response size is capped (1 MB read). Only `text/html` responses are parsed. |
| SEC-6 | The request sends an honest `User-Agent` that identifies the app, and no cookies or credentials. |
| SEC-7 | Retrieved text is treated as untrusted. It is length-limited, validated by the same Pydantic rules as manual input, and rendered in the UI with `textContent`. |
| SEC-8 | Error responses to the client are generic. They do not reveal why an address was blocked or any internal network details. |

## 4. API Surface (summary)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/applications` | Create (201) |
| GET | `/api/applications` | List, with query params `status`, `search`, `due_within_days`, `sort` |
| GET | `/api/applications/{id}` | Retrieve one |
| PATCH | `/api/applications/{id}` | Partial update (includes status changes) |
| DELETE | `/api/applications/{id}` | Delete (204) |
| POST | `/api/job-info` | Body `{"url": "..."}`. Returns `company`, `role`, `location`, `deadline` (each may be `null`) and an optional `message`. Does not save anything. |
| GET | `/health` | Liveness/readiness check for Docker and Kubernetes |
| GET | `/` | Serves the web UI |
| GET | `/docs` | Auto-generated Swagger UI (built into FastAPI) |

## 5. Non-Functional Requirements

| ID | Requirement |
|----|-------------|
| NFR-1 | Python 3.12, FastAPI, Pydantic v2, standard-library `sqlite3`. No ORM and no frontend framework. |
| NFR-2 | Layered code: routes, schemas, data access, database setup are in separate modules. |
| NFR-3 | Exactly 10 pytest API tests (section 7). Each test uses a fresh temporary database. |
| NFR-4 | Docker image runs as a non-root user and has a health check. |
| NFR-5 | Kubernetes manifests: Deployment, Service, PersistentVolumeClaim, ConfigMap. Liveness and readiness probes use `/health`. |
| NFR-6 | GitHub Actions: on every push and pull request run tests; on `main` also build and push the image. |
| NFR-7 | Deployed on AWS (EC2 with k3s, images in ECR). Because the app has no login, it is reached through a secure AWS SSM tunnel and not exposed publicly. |
| NFR-8 | README covers setup, API usage, architecture and deployment. |
| NFR-9 | No secrets in the repository. |

## 6. Out of Scope

Authentication and multiple users, email reminders, file uploads, pagination, database migrations tooling, Postgres, a JavaScript framework.

For FR-8 specifically: AI or LLM extraction, browser automation (Selenium, Playwright), JavaScript-rendered pages, sites that require login (for example most of LinkedIn), crawling or scraping multiple pages, robots.txt-based crawling, proxies, caching, and background jobs. Many sites will simply return partial or no data, and that is an accepted outcome. Several are mentioned in the README as "future improvements".

## 7. Acceptance: the 10 pytest tests

These map directly to the CV claim: "application management, status updates, input validation and error handling".

| # | Test | Category |
|---|------|----------|
| 1 | Create an application, expect 201 and a generated id | Management |
| 2 | List applications returns all created items | Management |
| 3 | Get one application by id | Management |
| 4 | Update fields with PATCH | Management |
| 5 | Delete an application, then GET returns 404 | Management |
| 6 | Change status via PATCH and see it persisted | Status updates |
| 7 | Filter list by status | Status updates |
| 8 | Missing required field returns 422 | Validation |
| 9 | Invalid status value or bad date returns 422 | Validation |
| 10 | Get, update and delete an unknown id returns 404 | Error handling |

**Tests for FR-8 (decision needed):** the CV says "10 automated API tests", so the 10 tests above stay exactly as listed and cover the CRUD API only. The URL feature has security logic (SSRF checks, metadata extraction) that is worth testing. Recommendation: put those in a separate file `tests/test_job_fetcher.py` as small unit tests with no real network access. The README would then say "10 API tests plus N unit tests for the job fetcher", which keeps the CV claim accurate. Alternative: do not test the feature automatically (not recommended for the SSRF code).

Deadline filtering (FR-3.3) and `days_until_deadline` get covered inside tests 2 and 7 only if it keeps the count at 10. Otherwise they are verified manually and in the UI.
