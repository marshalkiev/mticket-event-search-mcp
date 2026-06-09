import pytest

from ticketmaster_mcp import db


@pytest.fixture(autouse=True)
def clean_engine(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db.reset_engine()
    yield
    db.reset_engine()


def test_normalize_db_url_rewrites_bare_postgres_scheme():
    assert db.normalize_db_url("postgres://u:p@h:5432/d") == (
        "postgresql+psycopg://u:p@h:5432/d"
    )


def test_normalize_db_url_rewrites_postgresql_scheme():
    assert db.normalize_db_url("postgresql://u:p@h/d") == "postgresql+psycopg://u:p@h/d"


def test_normalize_db_url_keeps_explicit_driver():
    url = "postgresql+psycopg://u:p@h/d"
    assert db.normalize_db_url(url) == url


def test_get_engine_returns_none_without_database_url():
    assert db.get_engine() is None


def test_get_engine_builds_engine_and_caches_it(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost:5/d")
    engine = db.get_engine()
    assert engine is not None
    assert engine.url.drivername == "postgresql+psycopg"
    assert db.get_engine() is engine


def test_schema_tables_present():
    names = set(db.metadata.tables)
    assert {"events", "searches", "search_events"} <= names
    assert "result_limit" in db.searches.c
    assert "position" in db.search_events.c
    assert db.events.c.tm_id.unique
