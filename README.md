# Internship Application Tracker

[![CI](https://github.com/elinpeng/internship-application-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/elinpeng/internship-application-tracker/actions/workflows/ci.yml)

A web application for students to track internship applications: where they applied, the current status, and upcoming deadlines. It is a personal portfolio project built to practise Python backend development and cloud-native delivery: a FastAPI REST API, a vanilla JavaScript interface, SQLite storage, Docker, Kubernetes, GitHub Actions and AWS.

![Dashboard on AWS](docs/screenshots/dashboard.png)

## Contents
[Features](#features) · [Screenshots](#screenshots) · [Technology stack](#technology-stack) · [Architecture](#architecture) · [Project structure](#project-structure) · [API](#rest-api) · [Data and validation](#data-and-validation) · [Testing](#testing) · [Run locally](#run-locally) · [Docker](#docker) · [Kubernetes](#kubernetes) · [CI/CD](#cicd-with-github-actions) · [AWS](#aws-deployment) · [Security](#security-measures) · [Design decisions](#design-decisions-and-trade-offs) · [Limitations](#known-limitations) · [Cost and teardown](#aws-cost-management-and-teardown)

## Features
- **Create, view, edit and delete** applications (company, role, location, deadline, job link, notes).
- **Status tracking** with six states: wishlist, applied, interview, offer, rejected, withdrawn. The status can be changed directly in the table.
- **Search, filter and sort:** text search on company and role, filter by status, filter by "due within 7 or 30 days", sort by newest or by deadline.
- **Deadline management:** the server calculates the days remaining. The interface highlights deadlines within 7 days and overdue ones, but only for open applications (wishlist, applied, interview).
- **Fetch job information from a URL:** paste a job posting link and the app tries to fill in company, position, location and deadline. See [below](#fetching-job-information-from-a-url).
- **Input validation** on the server with Pydantic. Errors are shown in the form.
- **Responsive layout** that turns the table into cards on small screens.

### Fetching job information from a URL
The user pastes a link and clicks **Fetch job information**. The server downloads that one page and reads only four values: company, position, location and application deadline.
- Values come from the page's schema.org `JobPosting` JSON-LD metadata. Nothing is guessed. Titles, `og:` tags and site names are not used, because they often name the job board instead of the employer.
- If `validThrough` is missing, the deadline is read from the job description, but only right after an explicit phrase such as *Sista ansökningsdagen*, *Application deadline* or *Closing date*. A date without a year is accepted only when the posting date makes the year certain.
- Fields that cannot be found stay empty without an error message. Fields the user already typed are never overwritten, and everything remains editable.
- If the site blocks access, times out or has no usable metadata, one short message is shown and the form stays usable. Manual entry always works.
- The feature does not bypass anything: no browser impersonation, no retries after 401/403/429, no JavaScript rendering, no AI. Sites that render their job data with JavaScript, or that block automated requests, return nothing.

## Screenshots
All screenshots were taken from the application running on AWS, reached through the private Systems Manager tunnel at `localhost:8082`.

**Add application form after clicking "Fetch job information"**

![Add application form with URL auto-fill](docs/screenshots/add-form-autofill.png)

**Mobile view** (captured with Chrome DevTools device emulation, iPhone 16 Pro Max). On small screens the table becomes a list of cards. The second image shows the rest of the same list.

<p>
  <img src="docs/screenshots/mobile.png" width="300" alt="Mobile view, upper part of the dashboard">
  &nbsp;
  <img src="docs/screenshots/mobile-continued.png" width="300" alt="Mobile view, lower part of the dashboard">
</p>

## Technology stack
| Layer | Technology | Why |
|---|---|---|
| API | Python 3.12, FastAPI, Uvicorn | Type hints drive validation and automatic OpenAPI docs (`/docs`). |
| Validation | Pydantic v2 | Bad input is rejected before any application code runs. |
| Database | SQLite (standard `sqlite3` module) | No server to run, a single file, visible SQL. No ORM, so there is less to learn and explain. |
| Frontend | HTML, CSS, vanilla JavaScript (`fetch`) | No build step and no framework. Served by the same FastAPI process. |
| HTTP client for URL fetch | Standard library (`http.client`), `certifi` | Full control over addresses and redirects. `certifi` provides trusted root certificates. |
| Tests | pytest, httpx (FastAPI test client) | |
| Containers | Docker | Same image locally, in Kubernetes and on AWS. |
| Orchestration | Kubernetes (Docker Desktop locally, k3s on AWS) | |
| CI/CD | GitHub Actions | |
| Cloud | AWS: EC2, ECR, IAM (OIDC), Systems Manager | |

## Architecture

### Runtime
```mermaid
flowchart LR
    B["Browser<br/>HTML / CSS / JS"] -- "fetch(), JSON" --> R
    subgraph C["Container (one FastAPI process, Uvicorn)"]
        R["Routers<br/>applications, job-info"] --> S["Pydantic schemas<br/>validation"]
        R --> P["Repository<br/>SQL queries"]
        R --> J["job_fetcher<br/>URL checks, download, extraction"]
        P --> D[("SQLite file<br/>/data/applications.db")]
        ST["Static files<br/>/ and /static"]
    end
    B -- "GET /" --> ST
    J -- "HTTPS GET, public IPs only" --> W["Job posting website"]
    V[("Persistent volume")] --- D
```

The API layer only handles HTTP concerns, the schemas validate and shape JSON, and the repository is the only module that contains SQL. The browser keeps no copy of the data: after each change it requests the list again from the server.

### Delivery and hosting
```mermaid
flowchart TB
    DEV["git push to main"] --> GH
    subgraph GH["GitHub Actions"]
        direction TB
        T["Job 1: pytest"] --> DB["Job 2: Docker build and smoke test"]
        DB --> DP["Job 3: deploy (main only)"]
    end
    DP -- "OIDC login, docker push" --> ECR
    DP -- "SSM Run Command" --> EC2
    subgraph AWS["AWS eu-north-1"]
        direction TB
        ECR[("Amazon ECR")] -- "image pull" --> EC2["EC2 t3.small<br/>k3s (Kubernetes)<br/>Deployment, Service, PVC"]
    end
    ME["Developer laptop"] -- "SSM port-forward tunnel<br/>localhost:8082" --> EC2
```
The EC2 security group has no inbound rules. The application is reached only through an AWS Systems Manager tunnel that uses the developer's AWS login.

## Project structure
```
app/
  main.py               FastAPI app, startup (creates the table), /health, serves the UI
  config.py             settings from environment variables (DATABASE_PATH)
  database.py           SQLite connection and table creation
  schemas.py            Pydantic models and the Status enum
  repository.py         all SQL (parameterized)
  job_fetcher.py        URL validation, SSRF protection, download, metadata extraction
  routers/
    applications.py     CRUD endpoints with filters
    job_info.py         POST /api/job-info
  static/               index.html, styles.css, app.js
tests/
  conftest.py           temporary database per test
  test_applications.py  the 10 API tests
  test_job_fetcher.py   unit tests for the URL feature
k8s/                    Deployment, Service, PersistentVolumeClaim, ConfigMap
k8s/aws/                extra NodePort Service for the AWS setup
deploy/                 EC2 bootstrap and deploy scripts, IAM policy templates
.github/workflows/      ci.yml (test, build, deploy)
docs/                   requirements, design, implementation plan, AWS guide, screenshots
Dockerfile
```

## REST API
Interactive documentation is available at `/docs` (Swagger UI, generated by FastAPI). All request and response bodies are JSON.

| Method | Path | Description | Success |
|---|---|---|---|
| POST | `/api/applications` | Create an application | 201 |
| GET | `/api/applications` | List, with optional filters | 200 |
| GET | `/api/applications/{id}` | Get one | 200 |
| PATCH | `/api/applications/{id}` | Partial update (including status changes) | 200 |
| DELETE | `/api/applications/{id}` | Delete | 204 |
| POST | `/api/job-info` | Read job details from a URL. Saves nothing. | 200 |
| GET | `/health` | Used by Docker and Kubernetes probes | 200 |

Errors: `404` for an unknown id, `422` for invalid input. Both return `{"detail": ...}`.

**List filters** (all optional, combinable): `status`, `search` (company or role, case-insensitive), `due_within_days` (0 or more), `sort` (`created` or `deadline`; applications without a deadline come last).

**Create**
```http
POST /api/applications
{ "company": "Northwind Labs", "role": "Backend Intern", "status": "applied",
  "deadline": "2026-12-02", "location": "Stockholm" }
```
```json
{
  "id": 1, "company": "Northwind Labs", "role": "Backend Intern", "status": "applied",
  "deadline": "2026-12-02", "location": "Stockholm", "job_url": null, "notes": null,
  "days_until_deadline": 3,
  "created_at": "2026-11-29T16:16:50Z", "updated_at": "2026-11-29T16:16:50Z"
}
```
`days_until_deadline` is computed on every read (negative means overdue, `null` means no deadline). It is not stored, because a stored value would be wrong the next day.

**Change only the status**
```http
PATCH /api/applications/1
{ "status": "interview" }
```

**Validation error (422)**
```http
POST /api/applications
{ "company": "Acme" }
```
```json
{ "detail": [ { "type": "missing", "loc": ["body", "role"], "msg": "Field required" } ] }
```

**Job information** (the response is shaped like this; the values depend on the page)
```http
POST /api/job-info
{ "url": "https://example.com/jobs/123" }
```
```json
{ "company": "Example AB", "role": "Backend Intern", "location": "Stockholm, SE",
  "deadline": "2026-12-20", "message": null }
```
If the page cannot be read, the response is still `200`, with the four fields `null` and a short generic `message`. The detailed reason is written to the server log only.

## Data and validation

**Table `applications`** (SQLite): `id`, `company`, `role`, `status`, `deadline` (ISO date text), `location`, `job_url`, `notes`, `created_at`, `updated_at`. A `CHECK` constraint limits `status` to the six allowed values, as a second guard behind the API validation. The table is created automatically at startup.

**Pydantic rules**
- `company` and `role`: required, whitespace trimmed, 1 to 100 characters.
- `status`: one of the six enum values. The default is `wishlist`.
- `deadline`: a real calendar date (`YYYY-MM-DD`). Impossible dates such as `2026-13-45` are rejected.
- `job_url`: a valid `http` or `https` URL.
- `location` up to 100 characters, `notes` up to 2000.
- In `PATCH`, only fields the client actually sent are changed (`exclude_unset`). Sending `null` for `company`, `role` or `status` is rejected, because those columns are required.

All SQL uses `?` placeholders. Column names in `UPDATE` statements come from a fixed whitelist, never from user input, and the sort order is chosen from a fixed mapping.

## Testing
```
pytest -v
```
**Result: 79 tests, all passing** locally and in GitHub Actions (see the badge above).

| File | Tests | Covers |
|---|---|---|
| `tests/test_applications.py` | **10 API tests** | Create, list, get, update, delete; status change and filter by status; missing field returns 422; bad status or date returns 422; unknown id returns 404 for GET, PATCH and DELETE |
| `tests/test_job_fetcher.py` | 69 cases from 30 test functions (several are parameterized) | URL validation, blocked private, loopback and link-local addresses, redirects to private addresses, connection to the checked IP without a second DNS lookup, extraction rules, deadline phrases in Swedish and English, no guessing |

Each API test uses a fresh temporary SQLite database, so tests cannot affect each other. The job fetcher tests never use the real internet: the HTTP function is replaced by a fake, DNS is stubbed, and one test starts a throwaway local HTTP server.

## Run locally
Requires Python 3.12 or newer.
```
git clone https://github.com/elinpeng/internship-application-tracker.git
cd internship-application-tracker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```
Open <http://localhost:8000> for the interface and <http://localhost:8000/docs> for the API documentation. The database file is created at `data/applications.db` (change it with the `DATABASE_PATH` environment variable). Run the tests with `pytest`.

## Docker
```
docker build -t internship-tracker .
docker run -d --name tracker -p 8000:8000 -v tracker-data:/data internship-tracker
```
- Based on `python:3.12-slim`. Dependencies are installed before the code is copied, so Docker's layer cache skips the slow step when only code changes.
- Runs as a non-root user (`appuser`). The SQLite file is in `/data`, which should be a volume so the data survives the container.
- A `HEALTHCHECK` calls `/health`. `docker ps` shows `healthy`.
- `.dockerignore` keeps tests, docs, local databases and `.env` files out of the image.

Verified: image build, healthy status, persistence after removing and recreating the container, and non-root user.

## Kubernetes
The manifests in `k8s/` were verified on Docker Desktop's built-in Kubernetes.
```
docker build -t internship-tracker:1.0 .
kubectl apply -f k8s/
kubectl port-forward svc/internship-tracker 8081:80
```
| Object | Role |
|---|---|
| Deployment | Keeps one Pod running. `replicas: 1` and `strategy: Recreate` are deliberate choices for this project's storage model (see below). |
| Pod | One container, with CPU and memory requests and limits. Runs as user 10001 with all Linux capabilities dropped and privilege escalation disabled. |
| Service | A stable name and address in front of the Pod. |
| PersistentVolumeClaim | 1 GiB of storage that outlives any Pod. |
| ConfigMap | Sets `DATABASE_PATH`. |
| Readiness probe | `/health`. A failing Pod is removed from the Service but not restarted. |
| Liveness probe | `/health`. Repeated failures restart the container. |

**Why one replica and `Recreate`:** this project keeps its data in one SQLite file on one `ReadWriteOnce` volume. Running a second Pod against that file, which is what the default rolling update briefly does, would put two writers on it. A single replica with `Recreate` (stop the old Pod, then start the new one) is a deliberate fit for that storage model, not a statement that SQLite can never be used in other setups. The trade-off is no horizontal scaling and a few seconds of downtime per update. A client-server database such as PostgreSQL would remove this constraint.

Verified: the Pod reaches 1/1 Running, the volume is Bound, a deleted Pod is recreated automatically, and the data is still there afterwards.

## CI/CD with GitHub Actions
Defined in [`.github/workflows/ci.yml`](.github/workflows/ci.yml). It runs on every push to `main` and on every pull request.

1. **Run pytest** (continuous integration): Python 3.12, installs dependencies, runs all 79 tests.
2. **Build and smoke-test Docker image** (continuous integration): runs only if the tests passed. Builds the image, starts the container, calls `/health` and `/`, and prints the container user (`appuser`).
3. **Deploy to AWS** (**continuous deployment**): runs only for pushes to `main`, after the two jobs above passed, and only when the repository variable `AWS_DEPLOY_ENABLED` is `true`.
   - GitHub proves its identity to AWS with **OIDC**, so no AWS keys are stored in GitHub. The IAM role can only be assumed from this repository's `main` branch.
   - The role may push to one ECR repository and run one command on one instance.
   - The image is tagged with the commit SHA and pushed to ECR. A Systems Manager command then makes the instance check out that commit and run `deploy/deploy.sh`, which applies the Kubernetes manifests and waits for the rollout.
   - The job fails with the instance's output if the deployment does not succeed.

Every push to `main` that passes the checks is deployed automatically, with no manual approval step. A deployment restarts the single Pod, so the app is unavailable for a few seconds.

## AWS deployment
Deployed and verified on 29 November 2026, including an automated deployment from a push.

- **Region:** `eu-north-1` (Stockholm).
- **Compute:** one EC2 `t3.small` running **k3s**, a lightweight Kubernetes distribution. It runs the same Deployment, Service and PersistentVolumeClaim as the local setup, plus a NodePort Service (`k8s/aws/`).
- **Images:** Amazon ECR, keeping the last 5 images, with scan on push.
- **Storage:** the persistent volume is a directory on the instance's encrypted 20 GB EBS disk.
- **Access:** the security group has **no inbound rules**, and there is no SSH. The application has no login, so it is not exposed to the internet. It is reached through an AWS Systems Manager port-forward tunnel:
  ```
  aws ssm start-session --target <instance-id> \
    --document-name AWS-StartPortForwardingSession \
    --parameters '{"portNumber":["30080"],"localPortNumber":["8082"]}'
  ```
  The application is then at `http://localhost:8082`. Verified: pages load, data can be added and survives a page refresh and a Pod replacement, and a request to the instance's public IP gets no response.
- **Account:** an AWS Free plan account, so the hosting is paid from credits.

Because access is private, this repository has no public demo link. The [screenshots](#screenshots) show the application running on AWS.

The full step-by-step guide, including IAM policies and commands, is in [`docs/aws-deployment.md`](docs/aws-deployment.md).

## Security measures
**Application**
- All SQL is parameterized. Update columns and sort order come from fixed lists.
- Pydantic validates every request body, query parameter and path parameter.
- The interface writes user text with `textContent`, never `innerHTML`, which prevents cross-site scripting.
- Error responses never include internal details. The job fetcher logs the failure reason on the server only, and logs only the hostname.

**URL fetching (SSRF protection)**
- Only `http` and `https`. No embedded credentials, maximum URL length 2048.
- The hostname is resolved, and the request is refused unless every returned address is a public one. Loopback, private ranges, link-local (including the cloud metadata address `169.254.169.254`), reserved and multicast addresses are refused, for IPv4 and IPv6. Disguised forms such as `http://2130706433/` are caught because the check uses the resolved address.
- **DNS rebinding:** the name is resolved once, and the connection goes to that exact checked IP address. The real hostname is still used for the `Host` header and the TLS certificate check.
- Redirects are followed manually (maximum 3) and every target goes through the same checks.
- Timeouts (5 s per operation, 10 s total), a 1 MB size limit, HTML responses only, and no cookies. TLS certificates and hostnames are always verified.

**Container, Kubernetes and AWS**
- Non-root container, all Linux capabilities dropped, no privilege escalation.
- No secrets in the repository. GitHub uses OIDC, the instance uses an IAM role, and the developer signs in with temporary credentials.
- Least-privilege IAM: the deploy role is limited to one ECR repository, one command document and one instance, and can only be assumed from `main`.
- IMDSv2 required with hop limit 1, so containers cannot reach the instance metadata service. The disk is encrypted.
- No inbound network access. Management and access go through Systems Manager.

## Design decisions and trade-offs
| Decision | Reason | Trade-off |
|---|---|---|
| FastAPI | Pydantic validation, generated API docs, type hints. | Smaller ecosystem than Django or Flask. |
| `sqlite3`, no ORM | Few dependencies, the SQL is visible. | More hand-written SQL. Postgres with an ORM would suit a larger schema. |
| Layered code (router, schema, repository) | Each layer has one job and can be tested or replaced alone. | A few more files. |
| `PATCH` for updates | A client can change only the status without resending everything. | Clients must understand partial updates. |
| `days_until_deadline` computed, not stored | A stored value is wrong the next day. | Calculated on each read. |
| UI served by FastAPI, vanilla JS | One image and one deployment, no CORS, no build step. | Not how a large frontend would be built. |
| One replica and `Recreate` strategy | An intentional fit for a single SQLite file on a single volume: only one Pod ever writes to it. | No horizontal scaling and a few seconds of downtime on each deploy. A server database would remove the limit. |
| JSON-LD only for job details | It is explicit data, so nothing is guessed. | Many sites do not publish it, so results are often partial or empty. |
| Standard-library HTTP client | Needed to connect to a checked IP address and to control redirects. | More code than `requests`. |
| k3s on one EC2 instance | Real Kubernetes at a student-friendly price. | Not highly available. EKS costs far more for a control plane alone. |
| Private SSM tunnel instead of a public URL | The app has no login, so it must not be public. | Nobody else can open it. Screenshots stand in for a demo. |
| OIDC instead of stored AWS keys | Nothing long-lived to leak. | More setup. |

More detail is in [`docs/design.md`](docs/design.md) and [`docs/requirements.md`](docs/requirements.md).

## Known limitations
- **No authentication or user accounts.** It is a single-user tool, which is why the AWS deployment is private.
- **No backups.** On AWS, the data lives on the instance's disk and is deleted with the instance.
- **Single instance, single node.** No high availability or horizontal scaling, and a short downtime on each deployment.
- **No HTTPS on the application itself.** On AWS the tunnel is encrypted by Systems Manager.
- **Job auto-fill is best effort.** It needs `JobPosting` metadata in the page's HTML. Sites that render with JavaScript, block automated requests or publish no metadata return nothing, and list or career landing pages are not supported. `validThrough` is when a posting expires, which usually but not always equals the application deadline, so the interface asks the user to review the result.
- **Deadline dates** use the server's local date, which is UTC in the container, so "days left" can differ by one day from the user's date.
- No pagination, no database migrations, and no robots.txt check (the app makes one request per button click, like a link preview).
- Search is case-insensitive only for plain ASCII letters (a SQLite `LIKE` property).
- k3s is installed with its official install script at a pinned version.

## AWS cost management and teardown
**Cost.** The monthly estimate below uses prices read from AWS's Price List API for `eu-north-1`. Check current prices before you build your own.

| Item | Per month |
|---|---|
| EC2 `t3.small`, $0.0216 per hour | about $15.77 |
| Public IPv4 address, $0.005 per hour | about $3.65 |
| EBS gp3 20 GB, $0.0836 per GB-month | about $1.67 |
| ECR (under 1 GB), Systems Manager, IAM, Budgets | about $0 |
| **Total before tax** | **about $21** |

With Swedish VAT the total is about $26.50. The deployment was created on 29 November 2026 and is planned to run for about one month, paid from the AWS Free plan credits. It has not been torn down yet. Safety nets: a $25 monthly budget with alerts at 85% actual, 100% actual and 100% forecast, and a separate zero-spend budget.

**Teardown.** Always terminate the instance. A stopped instance still pays for its disk. Full commands and verification steps are in [`docs/aws-deployment.md`](docs/aws-deployment.md), Part E. In short:
```
gh variable set AWS_DEPLOY_ENABLED --body false          # stop automatic deployments
aws ec2 terminate-instances --instance-ids <instance-id>  # also deletes the disk and releases the public IP
aws ec2 wait instance-terminated --instance-ids <instance-id>
aws ec2 delete-security-group --group-id <sg-id>
aws ecr delete-repository --repository-name internship-tracker --force
# then delete the IAM roles, the instance profile and the GitHub OIDC provider
```
Afterwards, confirm that no instances, volumes, snapshots or addresses remain, and search the Tag Editor for the tag `Project=internship-tracker`. Keep the budgets. They are free.

## Documentation
[`docs/requirements.md`](docs/requirements.md) · [`docs/design.md`](docs/design.md) · [`docs/implementation-plan.md`](docs/implementation-plan.md) · [`docs/aws-deployment.md`](docs/aws-deployment.md)
