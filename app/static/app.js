/*
 * Internship Application Tracker: frontend.
 *
 * How it talks to the backend:
 *   1. The user does something (types in search, saves the form, changes a status).
 *   2. We call the API with fetch(), sending/receiving JSON.
 *   3. After any change we reload the list from the API and redraw the table.
 * The server is the single source of truth. The browser keeps no copy of the
 * data other than the list it last received.
 */

const API = "/api/applications";
const STATUSES = ["wishlist", "applied", "interview", "offer", "rejected", "withdrawn"];
const OPEN_STATUSES = ["wishlist", "applied", "interview"]; // deadlines only matter for these
const SOON_DAYS = 7;

let applications = []; // the list most recently received from the API

// ---------- Small helpers ----------

const $ = (id) => document.getElementById(id);

function capitalize(text) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Create an element. Text is set with textContent, which never interprets HTML (prevents XSS). */
function el(tag, { text, className, attrs } = {}, children = []) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  for (const [name, value] of Object.entries(attrs || {})) node.setAttribute(name, value);
  children.forEach((child) => node.append(child));
  return node;
}

function fillStatusOptions(select, includeAll) {
  if (includeAll) select.append(new Option("All statuses", ""));
  STATUSES.forEach((s) => select.append(new Option(capitalize(s), s)));
}

/** "2026-03-01" -> "Mar 1, 2026". Built from parts so the browser's timezone cannot shift the day. */
function formatDate(isoDate) {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, {
    month: "short", day: "numeric", year: "numeric",
  });
}

// ---------- API layer: the only place that calls fetch() ----------

/** Turn an error response body into a readable message. */
function describeError(status, body) {
  const detail = body && body.detail;
  if (typeof detail === "string") return detail; // e.g. 404: "Application 5 not found"
  if (Array.isArray(detail)) {
    // 422 from Pydantic: [{loc: ["body", "company"], msg: "..."}, ...]
    return detail
      .map((d) => `${d.loc[d.loc.length - 1]}: ${d.msg}`)
      .join("; ");
  }
  return `Request failed (${status})`;
}

async function request(method, url, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(url, options); // rejects only on network failure
  if (response.status === 204) return null; // DELETE: success with no body
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(describeError(response.status, data)); // 4xx/5xx do NOT reject by themselves
  return data;
}

// ---------- Loading and rendering the list ----------

function currentQuery() {
  const params = new URLSearchParams(); // handles URL encoding for us
  const search = $("search").value.trim();
  if (search) params.set("search", search);
  if ($("filter-status").value) params.set("status", $("filter-status").value);
  if ($("filter-due").value) params.set("due_within_days", $("filter-due").value);
  params.set("sort", $("sort").value);
  return params.toString();
}

function showPageMessage(message) {
  $("page-message").textContent = message || "";
  $("page-message").hidden = !message;
}

async function loadApplications() {
  try {
    applications = await request("GET", `${API}?${currentQuery()}`);
    showPageMessage("");
  } catch (error) {
    applications = [];
    showPageMessage(`Could not load applications: ${error.message}`);
  }
  render();
}

function deadlineCell(app) {
  if (!app.deadline) return el("span", { text: "No deadline", className: "cell-sub" });

  const parts = [el("div", { text: formatDate(app.deadline) })];
  // days_until_deadline is calculated by the server; negative means overdue.
  if (OPEN_STATUSES.includes(app.status)) {
    const days = app.days_until_deadline;
    let label, kind;
    if (days < 0) { label = `${-days} day${days === -1 ? "" : "s"} overdue`; kind = "overdue"; }
    else if (days === 0) { label = "Due today"; kind = "soon"; }
    else { label = `${days} day${days === 1 ? "" : "s"} left`; kind = days <= SOON_DAYS ? "soon" : "normal"; }
    parts.push(el("span", { text: label, className: `deadline-badge ${kind}` }));
  }
  return el("div", {}, parts);
}

function statusSelect(app) {
  const select = el("select", {
    className: "status-select",
    attrs: { "aria-label": `Status for ${app.company}`, "data-status": app.status },
  });
  fillStatusOptions(select, false);
  select.value = app.status;
  select.addEventListener("change", () => changeStatus(app.id, select.value));
  return select;
}

function renderRow(app) {
  const editBtn = el("button", { text: "Edit", className: "btn btn-small", attrs: { type: "button" } });
  const deleteBtn = el("button", { text: "Delete", className: "btn btn-small btn-danger", attrs: { type: "button" } });
  editBtn.addEventListener("click", () => openDialog(app));
  deleteBtn.addEventListener("click", () => deleteApplication(app));

  const titleCell = el("td", { attrs: { "data-label": "Company / Role" } }, [
    el("div", { text: app.company, className: "cell-title" }),
    el("div", { text: app.role, className: "cell-sub" }),
  ]);
  const locationCell = el("td", { text: app.location || "—", attrs: { "data-label": "Location" } });
  const deadline = el("td", { attrs: { "data-label": "Deadline" } }, [deadlineCell(app)]);
  const status = el("td", { attrs: { "data-label": "Status" } }, [statusSelect(app)]);
  const actions = el("td", { className: "actions" }, [editBtn, deleteBtn]);

  return el("tr", {}, [titleCell, locationCell, deadline, status, actions]);
}

function render() {
  const body = $("applications-body");
  body.replaceChildren(...applications.map(renderRow));

  const filtering = $("search").value || $("filter-status").value || $("filter-due").value;
  const empty = $("empty-state");
  empty.hidden = applications.length > 0 || !$("page-message").hidden;
  empty.textContent = filtering
    ? "No applications match your filters."
    : "No applications yet. Click “Add application” to start.";
  $("applications-table").hidden = applications.length === 0;
}

// ---------- Create, update, delete ----------

async function changeStatus(id, status) {
  try {
    await request("PATCH", `${API}/${id}`, { status }); // PATCH: send only what changed
    showPageMessage("");
  } catch (error) {
    showPageMessage(`Could not update status: ${error.message}`);
  }
  await loadApplications(); // always reload so the screen matches the server
}

async function deleteApplication(app) {
  if (!confirm(`Delete "${app.role}" at ${app.company}?`)) return;
  try {
    await request("DELETE", `${API}/${app.id}`);
    showPageMessage("");
  } catch (error) {
    showPageMessage(`Could not delete: ${error.message}`);
  }
  await loadApplications();
}

// ---------- Add / edit dialog ----------

let editingId = null; // null = adding, a number = editing that application

function openDialog(app) {
  editingId = app ? app.id : null;
  $("dialog-title").textContent = app ? "Edit application" : "Add application";
  $("app-form").reset();
  $("f-company").value = app?.company ?? "";
  $("f-role").value = app?.role ?? "";
  $("f-location").value = app?.location ?? "";
  $("f-deadline").value = app?.deadline ?? "";
  $("f-job-url").value = app?.job_url ?? "";
  $("f-notes").value = app?.notes ?? "";
  $("f-status").value = app?.status ?? "wishlist";
  showFormError("");
  showFetchMessage("");
  $("app-dialog").showModal();
}

function showFormError(message) {
  $("form-error").textContent = message;
  $("form-error").hidden = !message;
}

/** Read the form into the JSON the API expects. Empty optional fields become null. */
function readForm() {
  const optional = (id) => $(id).value.trim() || null;
  return {
    company: $("f-company").value.trim(),
    role: $("f-role").value.trim(),
    status: $("f-status").value,
    location: optional("f-location"),
    deadline: optional("f-deadline"),
    job_url: optional("f-job-url"),
    notes: optional("f-notes"),
  };
}

async function saveApplication(event) {
  event.preventDefault(); // stop the browser from submitting the form and reloading the page
  const payload = readForm();
  $("save-btn").disabled = true;
  try {
    if (editingId === null) await request("POST", API, payload);
    else await request("PATCH", `${API}/${editingId}`, payload);
    $("app-dialog").close();
    await loadApplications();
  } catch (error) {
    // The server is the authority on validation (Pydantic). We just show its message.
    showFormError(error.message);
  } finally {
    $("save-btn").disabled = false;
  }
}

// ---------- Job information from a URL ----------

const FETCH_FAILED = "Couldn't retrieve job details automatically. Please enter them manually.";

function showFetchMessage(message) {
  $("fetch-message").textContent = message || "";
  $("fetch-message").hidden = !message;
}

/** Ask the server to read the posting, then fill only the fields that are still empty. */
async function fetchJobInfo() {
  const url = $("f-job-url").value.trim();
  if (!url) {
    showFetchMessage("Paste a job posting URL first, or fill in the details manually.");
    return;
  }

  const button = $("fetch-btn");
  button.disabled = true;
  button.textContent = "Fetching...";
  showFetchMessage("");
  try {
    // POST with the URL in the body keeps it out of query strings and server logs.
    const info = await request("POST", "/api/job-info", { url });
    const fields = { company: "f-company", role: "f-role", location: "f-location", deadline: "f-deadline" };
    let filled = false;
    for (const [key, inputId] of Object.entries(fields)) {
      const input = $(inputId);
      if (info[key] && !input.value.trim()) { // never overwrite what the user typed
        input.value = info[key];
        filled = true;
      }
    }
    // A missing single value is not an error, so nothing is said about it.
    showFetchMessage(info.message || (filled ? "Job details added. Please review them." : ""));
  } catch (error) {
    showFetchMessage(FETCH_FAILED); // network down, server error, malformed request...
  } finally {
    button.disabled = false;
    button.textContent = "Fetch job information";
  }
}

// ---------- Startup ----------

function debounce(fn, ms) {
  let timer;
  return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), ms); };
}

function init() {
  fillStatusOptions($("filter-status"), true);
  fillStatusOptions($("f-status"), false);

  $("add-btn").addEventListener("click", () => openDialog(null));
  $("cancel-btn").addEventListener("click", () => $("app-dialog").close());
  $("app-form").addEventListener("submit", saveApplication);

  // Wait 300 ms after the last keystroke so we do not call the API on every letter.
  $("search").addEventListener("input", debounce(loadApplications, 300));
  ["filter-status", "filter-due", "sort"].forEach((id) => $(id).addEventListener("change", loadApplications));

  $("fetch-btn").addEventListener("click", fetchJobInfo);

  loadApplications();
}

init();
