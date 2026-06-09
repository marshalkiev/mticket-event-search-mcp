from datetime import date, timedelta

from ticketmaster_mcp.cache import compute_ttl, normalize_query


def _fingerprint(**overrides):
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
    fingerprint, _ = normalize_query(**params)
    return fingerprint


def test_location_is_case_and_whitespace_insensitive():
    assert _fingerprint(location="Berlin") == _fingerprint(location="  berlin ")


def test_different_limit_changes_fingerprint():
    assert _fingerprint(limit=5) != _fingerprint(limit=20)


def test_different_radius_changes_fingerprint():
    assert _fingerprint(radius_km=10) != _fingerprint(radius_km=50)


def test_open_window_differs_from_concrete_end():
    assert _fingerprint(end=None) != _fingerprint(end="2026-07-31")


def test_latlong_overrides_location():
    a = _fingerprint(location="Berlin", latitude=52.52, longitude=13.405)
    b = _fingerprint(location="Potsdam", latitude=52.52, longitude=13.405)
    assert a == b


def test_latlong_rounding_collapses_float_noise():
    a = _fingerprint(location=None, latitude=52.520001, longitude=13.405)
    b = _fingerprint(location=None, latitude=52.52, longitude=13.405)
    c = _fingerprint(location=None, latitude=52.53, longitude=13.405)
    assert a == b
    assert a != c


def test_keyword_and_category_normalized():
    assert _fingerprint(keyword=" Radiohead ", category="Music") == _fingerprint(
        keyword="radiohead", category="music"
    )


def test_empty_keyword_equals_none():
    assert _fingerprint(keyword="   ") == _fingerprint(keyword=None)


def test_normalized_dict_returned():
    _, norm = normalize_query(
        location=" Berlin ",
        latitude=None,
        longitude=None,
        radius_km=50,
        start="2026-07-01",
        end=None,
        category="Music",
        keyword=None,
        limit=20,
    )
    assert norm["location"] == "berlin"
    assert norm["category"] == "music"
    assert norm["end"] is None
    assert norm["start"] == "2026-07-01"


def test_ttl_short_when_window_includes_today():
    today = date(2026, 7, 1)
    assert compute_ttl("2026-07-01", today=today) == timedelta(minutes=15)


def test_ttl_short_when_start_in_past():
    today = date(2026, 7, 1)
    assert compute_ttl("2026-06-15", today=today) == timedelta(minutes=15)


def test_ttl_long_for_future_only_window():
    today = date(2026, 7, 1)
    assert compute_ttl("2026-07-02", today=today) == timedelta(minutes=1440)


def test_ttl_env_overrides(monkeypatch):
    today = date(2026, 7, 1)
    monkeypatch.setenv("TM_CACHE_TTL_TODAY_MINUTES", "5")
    monkeypatch.setenv("TM_CACHE_TTL_FUTURE_MINUTES", "120")
    assert compute_ttl("2026-07-01", today=today) == timedelta(minutes=5)
    assert compute_ttl("2026-08-01", today=today) == timedelta(minutes=120)
