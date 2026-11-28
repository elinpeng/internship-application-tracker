"""The 10 API tests for the applications endpoints."""

URL = "/api/applications"


def make_application(client, **overrides):
    """Helper: create an application through the API and return its JSON."""
    payload = {"company": "Acme", "role": "Backend Intern"}
    payload.update(overrides)
    response = client.post(URL, json=payload)
    assert response.status_code == 201
    return response.json()


# --- Application management -------------------------------------------------

def test_create_application(client):
    response = client.post(URL, json={"company": "  Acme  ", "role": "Backend Intern"})

    assert response.status_code == 201
    body = response.json()
    assert isinstance(body["id"], int)
    assert body["company"] == "Acme"  # whitespace trimmed
    assert body["status"] == "wishlist"  # default status
    assert body["deadline"] is None
    assert body["days_until_deadline"] is None


def test_list_applications(client):
    make_application(client, company="Acme")
    make_application(client, company="Globex")

    response = client.get(URL)

    assert response.status_code == 200
    assert {a["company"] for a in response.json()} == {"Acme", "Globex"}


def test_get_application_by_id(client):
    created = make_application(client, company="Initech")

    response = client.get(f"{URL}/{created['id']}")

    assert response.status_code == 200
    assert response.json()["company"] == "Initech"


def test_update_application_changes_only_sent_fields(client):
    created = make_application(client, location="Berlin")

    response = client.patch(f"{URL}/{created['id']}", json={"role": "Data Intern"})

    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "Data Intern"  # changed
    assert body["company"] == "Acme"  # untouched
    assert body["location"] == "Berlin"  # untouched


def test_delete_application(client):
    created = make_application(client)

    assert client.delete(f"{URL}/{created['id']}").status_code == 204
    assert client.get(f"{URL}/{created['id']}").status_code == 404


# --- Status updates ---------------------------------------------------------

def test_change_status_is_persisted(client):
    created = make_application(client)

    patch = client.patch(f"{URL}/{created['id']}", json={"status": "interview"})
    reloaded = client.get(f"{URL}/{created['id']}")

    assert patch.status_code == 200
    assert reloaded.json()["status"] == "interview"


def test_filter_by_status(client):
    make_application(client, company="A", status="applied")
    make_application(client, company="B", status="offer")
    make_application(client, company="C", status="applied")

    response = client.get(URL, params={"status": "applied"})

    assert response.status_code == 200
    assert {a["company"] for a in response.json()} == {"A", "C"}


# --- Input validation -------------------------------------------------------

def test_missing_required_field_returns_422(client):
    response = client.post(URL, json={"company": "Acme"})  # role is missing

    assert response.status_code == 422
    assert client.get(URL).json() == []  # nothing was saved


def test_invalid_status_or_date_returns_422(client):
    bad_status = client.post(URL, json={"company": "A", "role": "B", "status": "hired"})
    bad_date = client.post(URL, json={"company": "A", "role": "B", "deadline": "2026-13-45"})

    assert bad_status.status_code == 422
    assert bad_date.status_code == 422


# --- Error handling ---------------------------------------------------------

def test_unknown_id_returns_404(client):
    missing = f"{URL}/9999"

    assert client.get(missing).status_code == 404
    assert client.patch(missing, json={"role": "X"}).status_code == 404
    assert client.delete(missing).status_code == 404
    assert "not found" in client.get(missing).json()["detail"].lower()
