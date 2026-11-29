# Implementation Plan

Each phase ends with something you can run and check. We build one phase at a time, test it, then move on. Commit to Git at the end of each phase.

## Phase 1: Project setup and database
- [ ] `git init`, `.gitignore`, virtual environment
- [ ] `requirements.txt`, `requirements-dev.txt`
- [ ] `app/config.py`, `app/database.py` (connection, `init_db`)
- [ ] `app/main.py` with `/health`

**Done when:** `uvicorn app.main:app --reload` starts, `/health` returns OK, and the SQLite file with the `applications` table is created.
**You should be able to explain:** virtual environments, what uvicorn is, why config comes from environment variables.

## Phase 2: Schemas and CRUD API
- [ ] `app/schemas.py` (Status enum, Create/Update/Out models)
- [ ] `app/repository.py` (SQL for create, get, list, update, delete)
- [ ] `app/routers/applications.py` (5 endpoints, 404 handling)
- [ ] Register router in `main.py`

**Done when:** all CRUD calls work in Swagger UI at `/docs`, and bad input gives 422.
**Explain:** Pydantic validation, dependency injection, parameterized queries, PATCH vs PUT, status codes.

## Phase 3: Filtering, sorting and deadlines
- [ ] `status`, `search`, `due_within_days`, `sort` query params
- [ ] `days_until_deadline` in responses

**Done when:** each filter works in Swagger UI with sample data.
**Explain:** building SQL safely with optional filters, why derived values are computed rather than stored.

## Phase 4: Automated tests (exactly 10)
- [ ] `tests/conftest.py` with temp database and `TestClient`
- [ ] The 10 tests listed in `requirements.md` section 7

**Done when:** `pytest` shows `10 passed`. (Phase 5b adds a separate `test_job_fetcher.py`. Keep the 10 API tests in `test_applications.py` unchanged.)
**Explain:** fixtures, test isolation, dependency overrides, what each test proves.

## Phase 5: Web interface
- [ ] `index.html`, `styles.css`, `app.js`
- [ ] Table, add/edit form, status dropdown, filters, search, sorting, delete confirmation
- [ ] Deadline highlighting and error display
- [ ] Serve static files from FastAPI

**Done when:** you can run the full workflow in the browser at `http://localhost:8000`.
**Explain:** `fetch`, async/await, safe DOM updates (XSS), why UI and API share one origin.

## Phase 5b: Job information retrieval from a URL (added feature)
Built after the core web interface (Phase 5), so the form already exists.
- [ ] `app/job_fetcher.py`: URL validation, public-IP check, fetch with timeout/size cap, manual redirects, JSON-LD `JobPosting` extraction
- [ ] `app/routers/job_info.py`: `POST /api/job-info`, registered in `main.py`
- [ ] Frontend: URL field, "Fetch job information" button, fill empty fields only, informational message on failure
- [ ] `tests/test_job_fetcher.py`: unit tests with no real network (URL validation, blocked private/loopback/link-local addresses, extraction from sample HTML, missing fields stay `None`)
- [ ] Manual check with a few real posting URLs, including one that blocks access

**Done when:** a posting with JSON-LD fills the fields, a posting without it leaves them empty with no error, a blocked or invalid URL shows one short message, and `http://localhost`, `http://169.254.169.254` and `http://10.0.0.1` are refused.
**Explain:** what SSRF is and each defence layer, why redirects are handled manually, why only structured data is used (no guessing), what DNS rebinding is and how it is mitigated, why no BeautifulSoup/Selenium/AI.

## Phase 6: Docker
- [ ] `Dockerfile`, `.dockerignore`
- [ ] Build and run locally with a mounted volume

**Done when:** `docker run -p 8000:8000 -v tracker-data:/data ...` serves the app and data survives container restart.
**Explain:** image vs container, layer caching, non-root user, volumes.

## Phase 7: Kubernetes (local)
- [ ] `k8s/` manifests: Deployment, Service, PVC, ConfigMap
- [ ] Deploy on minikube or kind

**Done when:** pod is Ready, app reachable via port-forward, data survives a pod restart.
**Explain:** Deployment vs Pod vs Service, probes, PVC, why 1 replica with SQLite.

## Phase 8: CI with GitHub Actions
- [ ] `.github/workflows/ci.yml` running pytest on push and pull request
- [ ] Add Docker build step

**Done when:** a push to GitHub shows a green check.
**Explain:** workflow, job, step, runner, why CI matters.

## Phase 9: AWS hosting and CD
- [x] Choose option (design.md section 11) and confirm cost (see `docs/aws-deployment.md`)
- [x] Close the DNS rebinding gap in `job_fetcher.py` (done before deployment)
- [x] Prepare `deploy/` scripts, IAM policies, `k8s/aws/` and the guarded `deploy` job in `ci.yml`
- [ ] Billing alerts and budget, AWS CLI login
- [ ] Create resources one by one (ECR, IAM, security group, EC2)
- [ ] Turn on `AWS_DEPLOY_ENABLED` and check the first automated deployment
- [ ] Verify access through the SSM tunnel and data persistence
- [ ] After one month: teardown and verify no charges (Part E)
- [ ] Create ECR repository, push image from CI using OIDC
- [ ] Provision the cluster, apply manifests, expose a public URL
- [ ] Require IMDSv2 with hop limit 1 on the EC2 instance (SSRF mitigation for Phase 5b)
- [ ] Optional: deploy step in the workflow

**Done when:** the app is reachable at a public AWS URL.
**Explain:** ECR, IAM roles and least privilege, OIDC vs access keys, cost control.

## Phase 10: README and polish
- [ ] README: overview, features, screenshot, architecture diagram, local/Docker/Kubernetes setup, API reference, testing, CI/CD, AWS deployment, design decisions, future improvements
- [ ] Final check that every CV bullet is true of the repo

**Done when:** someone else can clone and run the project from the README alone.

## CV Traceability

| CV claim | Phase |
|----------|-------|
| REST API with FastAPI, CRUD, JSON | 1-3 |
| HTML/JS interface, status, filtering, deadlines, Pydantic | 2, 3, 5 |
| 10 pytest API tests | 4 |
| (Extra feature, not on the CV) URL job-info retrieval | 5b |
| Docker | 6 |
| Kubernetes | 7 |
| GitHub Actions CI/CD | 8, 9 |
| AWS hosting | 9 |
