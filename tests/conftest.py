"""Shared test setup."""
import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A test client backed by a brand-new temporary database.

    monkeypatch sets DATABASE_PATH for this test only. config.py reads the
    variable on every call, so the app uses the temp file with no changes to
    production code. Each test starts empty, so tests cannot affect each other.
    """
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    # `with` runs the app's startup code, which creates the table.
    with TestClient(app) as test_client:
        yield test_client
