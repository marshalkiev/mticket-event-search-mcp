from datetime import date

import pytest

from ticketmaster_mcp.server import (
    resolve_window,
    to_utc,
    validate_location,
)


def test_validate_location_accepts_city():
    validate_location("Berlin", None, None)  # no exception


def test_validate_location_accepts_latlong_pair():
    validate_location(None, 52.52, 13.405)  # no exception


def test_validate_location_rejects_nothing():
    with pytest.raises(ValueError, match="location"):
        validate_location(None, None, None)


def test_validate_location_rejects_half_a_pair():
    with pytest.raises(ValueError, match="latitude"):
        validate_location(None, 52.52, None)
    with pytest.raises(ValueError, match="longitude"):
        validate_location(None, None, 13.405)


def test_resolve_window_defaults_start_to_today():
    start, end = resolve_window(None, None, None)
    assert start == date.today().isoformat()
    assert end is None


def test_resolve_window_days_ahead_computes_end():
    start, end = resolve_window("2026-07-01", None, 30)
    assert start == "2026-07-01"
    assert end == "2026-07-31"


def test_resolve_window_explicit_end_wins():
    start, end = resolve_window("2026-07-01", "2026-07-10", 30)
    assert end == "2026-07-10"


def test_to_utc_start_and_end_of_day():
    assert to_utc("2026-07-01") == "2026-07-01T00:00:00Z"
    assert to_utc("2026-07-01", end_of_day=True) == "2026-07-01T23:59:59Z"
