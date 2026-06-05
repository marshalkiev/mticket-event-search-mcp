"""Live integration tests. Skipped automatically without a real API key.

Run with:  TICKETMASTER_API_KEY=<real key> pytest tests/test_integration.py -v
"""

import os

import pytest

from ticketmaster_mcp.server import search_events

pytestmark = pytest.mark.skipif(
    not os.environ.get("TICKETMASTER_API_KEY"),
    reason="requires a real TICKETMASTER_API_KEY",
)

REQUIRED_KEYS = {"name", "date", "venue", "town", "country", "url", "price_range"}


def test_city_search_returns_wellformed_events():
    out = search_events(location="London", days_ahead=30, limit=10)
    assert out["events"], "expected at least one event in London in the next 30 days"
    for event in out["events"]:
        assert REQUIRED_KEYS.issubset(event.keys())
    assert out["count"] == len(out["events"])


def test_latlong_radius_search_returns_events():
    # Central London coordinates.
    out = search_events(
        latitude=51.5074, longitude=-0.1278, radius_km=50, days_ahead=30, limit=10
    )
    assert out["events"], "expected events near central London"
    for event in out["events"]:
        assert REQUIRED_KEYS.issubset(event.keys())


def test_remote_location_returns_empty_cleanly():
    # Null Island (0,0) in the Atlantic with a tight radius and 1-day window.
    out = search_events(
        latitude=0.0, longitude=0.0, radius_km=1, days_ahead=1, limit=10
    )
    assert out["events"] == []
    assert "no events found" in out["note"]
