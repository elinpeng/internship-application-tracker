"""Application settings, read from environment variables.

Reading config from the environment (twelve-factor style) lets the same code
run locally, in tests, in Docker and in Kubernetes without changes.
"""
import os


def get_database_path() -> str:
    # Read at call time (not import time) so tests can change it per test.
    return os.environ.get("DATABASE_PATH", "data/applications.db")
