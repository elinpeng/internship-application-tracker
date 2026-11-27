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

## 4. API Surface (summary)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/applications` | Create (201) |
| GET | `/api/applications` | List, with query params `status`, `search`, `due_within_days`, `sort` |
| GET | `/api/applications/{id}` | Retrieve one |
| PATCH | `/api/applications/{id}` | Partial update (includes status changes) |
| DELETE | `/api/applications/{id}` | Delete (204) |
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
| NFR-7 | Deployed on AWS and reachable by a public URL. |
| NFR-8 | README covers setup, API usage, architecture and deployment. |
| NFR-9 | No secrets in the repository. |

## 6. Out of Scope

Authentication and multiple users, email reminders, file uploads, pagination, database migrations tooling, Postgres, a JavaScript framework. Several are mentioned in the README as "future improvements".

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

Deadline filtering (FR-3.3) and `days_until_deadline` get covered inside tests 2 and 7 only if it keeps the count at 10. Otherwise they are verified manually and in the UI.
