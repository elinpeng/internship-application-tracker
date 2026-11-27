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
    static/
      index.html
      styles.css
      app.js
  tests/
    conftest.py          temp database + TestClient fixture
    test_applications.py the 10 tests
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
| SQLite in Kubernetes: 1 replica + PVC, `Recreate` strategy | SQLite is a single file and does not support concurrent writers across pods. | No horizontal scaling. Postgres (RDS) is the documented upgrade path. |
| Tests use a temp DB per test | Tests are isolated and order-independent. Overriding the `DATABASE_PATH` setting keeps production code unchanged. | |

## 7. Frontend Design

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
| A. EC2 instance running k3s (lightweight Kubernetes) + ECR | Low (a small instance, about 1-2 GB RAM) | Medium | Real Kubernetes, affordable for a portfolio. **Recommended.** |
| B. Amazon EKS | The control plane alone is roughly $70+/month, plus nodes | Higher | Most "production-like". Pricey for a portfolio piece. |
| C. ECS Fargate | Low-medium | Medium | Not Kubernetes, so it does not match the CV claim. |

Final choice is made in the AWS phase. Verify current pricing then. Remember to stop or delete resources after demos to avoid charges.

## 12. Security Notes

- Parameterized SQL only.
- Input validated by Pydantic at the boundary.
- Safe DOM rendering in the UI.
- Non-root container.
- No credentials in the repo. GitHub secrets and OIDC for CI.
- No authentication in v1. The README must say the app is not meant to be exposed with sensitive data until auth is added.
