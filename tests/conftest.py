import pytest

from ticketmaster_mcp import db


@pytest.fixture(autouse=True)
def no_ambient_database(monkeypatch):
    """Keep unit tests cache-free even when DATABASE_URL is exported."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db.reset_engine()
    yield
    db.reset_engine()
