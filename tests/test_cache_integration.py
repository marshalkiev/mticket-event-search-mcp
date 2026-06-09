"""Integration tests for the cache repository against a real PostgreSQL.

Gated: set TM_TEST_DATABASE_URL to a PostgreSQL URL with permission to
create/drop tables, e.g. postgresql+psycopg://postgres:x@localhost:5434/postgres
"""

import os
from datetime import datetime, timedelta, timezone

import pytest

from ticketmaster_mcp import db
from ticketmaster_mcp.cache import get_cached_events, normalize_query, store_search

pytestmark = pytest.mark.skipif(
    not os.environ.get("TM_TEST_DATABASE_URL"),
    reason="requires TM_TEST_DATABASE_URL pointing at a PostgreSQL instance",
)

NOW = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)

EVENTS = [
    {
        "name": "Radiohead Live",
        "date": "2026-07-01T20:00:00",
        "venue": "Mercedes-Benz Arena",
        "town": "Berlin",
        "country": "Germany",
        "url": "https://www.ticketmaster.com/event/radiohead",
        "price_range": "45.0-120.0 EUR",
        "tm_id": "tm-1",
    },
    {
        "name": "Open Air Festival",
        "date": "2026-07-05",
        "venue": "Tempelhof Field",
        "town": "Berlin",
        "country": "Germany",
        "url": "https://www.ticketmaster.com/event/openair",
        "price_range": None,
        "tm_id": "tm-2",
    },
]


@pytest.fixture()
def engine():
    from sqlalchemy import create_engine

    engine = create_engine(db.normalize_db_url(os.environ["TM_TEST_DATABASE_URL"]))
    db.metadata.drop_all(engine)
    db.metadata.create_all(engine)
    yield engine
    db.metadata.drop_all(engine)
    engine.dispose()


def _norm(**overrides):
    params = dict(
        location="Berlin",
        latitude=None,
        longitude=None,
        radius_km=50,
        start="2026-07-01",
        end="2026-07-31",
        category="music",
        keyword=None,
        limit=20,
    )
    params.update(overrides)
    return normalize_query(**params)


def test_store_then_fetch_round_trip_preserves_order_and_count(engine):
    fingerprint, norm = _norm()
    store_search(engine, fingerprint, norm, EVENTS, None, NOW)

    hit = get_cached_events(engine, fingerprint, NOW + timedelta(minutes=1))
    assert hit == {"events": EVENTS, "count": 2}


def test_miss_for_unknown_fingerprint(engine):
    assert get_cached_events(engine, "deadbeef", NOW) is None


def test_expired_search_returns_none(engine):
    fingerprint, norm = _norm()
    store_search(engine, fingerprint, norm, EVENTS, None, NOW)

    much_later = NOW + timedelta(days=30)
    assert get_cached_events(engine, fingerprint, much_later) is None


def test_restore_refreshes_expiry_and_replaces_events(engine):
    fingerprint, norm = _norm()
    store_search(engine, fingerprint, norm, EVENTS, None, NOW)

    later = NOW + timedelta(hours=12)
    store_search(engine, fingerprint, norm, [EVENTS[1]], None, later)

    hit = get_cached_events(engine, fingerprint, later + timedelta(minutes=1))
    assert hit == {"events": [EVENTS[1]], "count": 1}


def test_event_upsert_updates_fields_on_tm_id_conflict(engine):
    fingerprint, norm = _norm()
    store_search(engine, fingerprint, norm, EVENTS, None, NOW)

    updated = dict(EVENTS[0], price_range="50.0-130.0 EUR")
    store_search(engine, fingerprint, norm, [updated, EVENTS[1]], None, NOW)

    hit = get_cached_events(engine, fingerprint, NOW + timedelta(minutes=1))
    assert hit["events"][0]["price_range"] == "50.0-130.0 EUR"


def test_empty_result_note_round_trips(engine):
    fingerprint, norm = _norm(location="Nowhere")
    store_search(engine, fingerprint, norm, [], "no events found for these criteria", NOW)

    hit = get_cached_events(engine, fingerprint, NOW + timedelta(minutes=1))
    assert hit == {"events": [], "note": "no events found for these criteria"}


def test_event_without_tm_id_skips_caching(engine):
    fingerprint, norm = _norm()
    no_id = dict(EVENTS[0], tm_id=None)
    store_search(engine, fingerprint, norm, [no_id], None, NOW)

    assert get_cached_events(engine, fingerprint, NOW + timedelta(minutes=1)) is None
