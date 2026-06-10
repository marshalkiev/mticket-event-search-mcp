import logging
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


import httpx

import ticketmaster_mcp.server as server_module
from ticketmaster_mcp.ticketmaster import DISCOVERY_URL
from ticketmaster_mcp.server import search_events


def _patch_search(monkeypatch, result=None, exc=None):
    def fake_search(params, transport=None):
        if exc is not None:
            raise exc
        return result

    monkeypatch.setattr(server_module, "search", fake_search)


def test_search_events_requires_api_key(monkeypatch):
    monkeypatch.delenv("TICKETMASTER_API_KEY", raising=False)
    with pytest.raises(ValueError, match="TICKETMASTER_API_KEY"):
        search_events(location="Berlin")


def test_search_events_returns_mapped_events(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    raw = {
        "_embedded": {
            "events": [
                {
                    "name": "Show",
                    "dates": {"start": {"localDate": "2026-07-01"}},
                    "_embedded": {"venues": [{"name": "Hall", "city": {"name": "Berlin"}}]},
                }
            ]
        }
    }
    _patch_search(monkeypatch, result=raw)
    out = search_events(location="Berlin", days_ahead=30)
    assert out["count"] == 1
    assert out["events"][0]["name"] == "Show"
    assert out["events"][0]["town"] == "Berlin"


def test_search_events_empty_returns_note(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    _patch_search(monkeypatch, result={"_embedded": {"events": []}})
    out = search_events(location="Nowhere")
    assert out["events"] == []
    assert "no events found" in out["note"]


def test_search_events_invalid_location_makes_no_call(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")

    def boom(params, transport=None):
        raise AssertionError("search must not be called")

    monkeypatch.setattr(server_module, "search", boom)
    with pytest.raises(ValueError, match="location"):
        search_events()


def test_search_events_maps_401_to_clean_message(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    request = httpx.Request("GET", DISCOVERY_URL)
    response = httpx.Response(401, request=request)
    _patch_search(
        monkeypatch,
        exc=httpx.HTTPStatusError("401", request=request, response=response),
    )
    with pytest.raises(RuntimeError, match="API key"):
        search_events(location="Berlin")


def test_search_events_maps_network_error(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    request = httpx.Request("GET", DISCOVERY_URL)
    _patch_search(monkeypatch, exc=httpx.ConnectError("boom", request=request))
    with pytest.raises(RuntimeError, match="reach Ticketmaster"):
        search_events(location="Berlin")


def test_search_events_maps_429_to_rate_limit_message(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    request = httpx.Request("GET", DISCOVERY_URL)
    response = httpx.Response(429, request=request)
    _patch_search(
        monkeypatch,
        exc=httpx.HTTPStatusError("429", request=request, response=response),
    )
    with pytest.raises(RuntimeError, match="rate limit"):
        search_events(location="Berlin")


RAW_RESPONSE = {
    "_embedded": {
        "events": [
            {
                "id": "tm-1",
                "name": "Show",
                "dates": {"start": {"localDate": "2026-07-01"}},
                "_embedded": {"venues": [{"name": "Hall", "city": {"name": "Berlin"}}]},
            }
        ]
    }
}


def _forbid_repo_calls(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("cache repository must not be touched")

    monkeypatch.setattr(server_module.cache, "get_cached_events", boom)
    monkeypatch.setattr(server_module.cache, "store_search", boom)


def test_no_database_url_skips_cache_entirely(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    _forbid_repo_calls(monkeypatch)
    _patch_search(monkeypatch, result=RAW_RESPONSE)
    out = search_events(location="Berlin")
    assert out["count"] == 1


def test_cache_hit_skips_api_call(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    monkeypatch.setattr(server_module.db, "get_engine", lambda: object())
    cached = {"events": [{"name": "Cached Show"}], "count": 1}
    monkeypatch.setattr(
        server_module.cache, "get_cached_events", lambda engine, fp, now: cached
    )

    def no_api(params, transport=None):
        raise AssertionError("API must not be called on cache hit")

    monkeypatch.setattr(server_module, "search", no_api)
    assert search_events(location="Berlin") is cached


def test_cache_miss_calls_api_and_stores(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    engine = object()
    monkeypatch.setattr(server_module.db, "get_engine", lambda: engine)
    monkeypatch.setattr(
        server_module.cache, "get_cached_events", lambda engine, fp, now: None
    )
    stored = {}

    def fake_store(engine_arg, fingerprint, norm, events, note, now):
        stored.update(
            engine=engine_arg, fingerprint=fingerprint, norm=norm, events=events, note=note
        )

    monkeypatch.setattr(server_module.cache, "store_search", fake_store)
    _patch_search(monkeypatch, result=RAW_RESPONSE)

    out = search_events(location="Berlin", start_date="2026-07-01", days_ahead=30)
    assert out["count"] == 1
    assert stored["engine"] is engine
    assert stored["norm"]["location"] == "berlin"
    assert stored["norm"]["start"] == "2026-07-01"
    assert stored["norm"]["end"] == "2026-07-31"
    assert stored["events"][0]["tm_id"] == "tm-1"
    assert stored["note"] is None


def test_empty_result_stores_note(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    monkeypatch.setattr(server_module.db, "get_engine", lambda: object())
    monkeypatch.setattr(
        server_module.cache, "get_cached_events", lambda engine, fp, now: None
    )
    stored = {}

    def fake_store(engine_arg, fingerprint, norm, events, note, now):
        stored.update(events=events, note=note)

    monkeypatch.setattr(server_module.cache, "store_search", fake_store)
    _patch_search(monkeypatch, result={"_embedded": {"events": []}})

    out = search_events(location="Nowhere")
    assert out["events"] == []
    assert stored["events"] == []
    assert "no events found" in stored["note"]


def test_cache_read_failure_falls_back_to_api(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    monkeypatch.setattr(server_module.db, "get_engine", lambda: object())

    def broken_read(engine, fp, now):
        raise ConnectionError("postgres down")

    monkeypatch.setattr(server_module.cache, "get_cached_events", broken_read)
    monkeypatch.setattr(server_module.cache, "store_search", broken_read)
    _patch_search(monkeypatch, result=RAW_RESPONSE)

    out = search_events(location="Berlin")
    assert out["count"] == 1


def test_cache_write_failure_still_returns_result(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    monkeypatch.setattr(server_module.db, "get_engine", lambda: object())
    monkeypatch.setattr(
        server_module.cache, "get_cached_events", lambda engine, fp, now: None
    )

    def broken_write(*args, **kwargs):
        raise ConnectionError("postgres down")

    monkeypatch.setattr(server_module.cache, "store_search", broken_write)
    _patch_search(monkeypatch, result=RAW_RESPONSE)

    out = search_events(location="Berlin")
    assert out["count"] == 1


def test_search_events_logs_invocation_and_result_count(monkeypatch, caplog):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    _patch_search(monkeypatch, result=RAW_RESPONSE)
    with caplog.at_level(logging.INFO, logger="ticketmaster_mcp.server"):
        search_events(location="Berlin", days_ahead=30)
    text = caplog.text
    assert "search_events" in text
    assert "Berlin" in text
    assert "cache disabled" in text
    assert "1 event" in text


def test_search_events_logs_cache_hit(monkeypatch, caplog):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    monkeypatch.setattr(server_module.db, "get_engine", lambda: object())
    cached = {"events": [{"name": "Cached Show"}], "count": 1}
    monkeypatch.setattr(
        server_module.cache, "get_cached_events", lambda engine, fp, now: cached
    )
    with caplog.at_level(logging.INFO, logger="ticketmaster_mcp.server"):
        search_events(location="Berlin")
    assert "cache hit" in caplog.text


def test_search_events_logs_cache_miss(monkeypatch, caplog):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    monkeypatch.setattr(server_module.db, "get_engine", lambda: object())
    monkeypatch.setattr(
        server_module.cache, "get_cached_events", lambda engine, fp, now: None
    )
    monkeypatch.setattr(server_module.cache, "store_search", lambda *a, **k: None)
    _patch_search(monkeypatch, result=RAW_RESPONSE)
    with caplog.at_level(logging.INFO, logger="ticketmaster_mcp.server"):
        search_events(location="Berlin")
    assert "cache miss" in caplog.text


def test_search_events_logs_missing_api_key(monkeypatch, caplog):
    monkeypatch.delenv("TICKETMASTER_API_KEY", raising=False)
    with caplog.at_level(logging.ERROR, logger="ticketmaster_mcp.server"):
        with pytest.raises(ValueError):
            search_events(location="Berlin")
    assert "TICKETMASTER_API_KEY" in caplog.text


def test_search_events_logs_http_error_with_status_and_body(monkeypatch, caplog):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    request = httpx.Request("GET", DISCOVERY_URL)
    response = httpx.Response(401, request=request, json={"fault": "bad key"})
    _patch_search(
        monkeypatch,
        exc=httpx.HTTPStatusError("401", request=request, response=response),
    )
    with caplog.at_level(logging.ERROR, logger="ticketmaster_mcp.server"):
        with pytest.raises(RuntimeError):
            search_events(location="Berlin")
    assert "401" in caplog.text
    assert "bad key" in caplog.text


def test_search_events_logs_network_error(monkeypatch, caplog):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    request = httpx.Request("GET", DISCOVERY_URL)
    _patch_search(monkeypatch, exc=httpx.ConnectError("boom", request=request))
    with caplog.at_level(logging.ERROR, logger="ticketmaster_mcp.server"):
        with pytest.raises(RuntimeError):
            search_events(location="Berlin")
    assert "ConnectError" in caplog.text


def test_search_events_logs_invalid_arguments(monkeypatch, caplog):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    with caplog.at_level(logging.ERROR, logger="ticketmaster_mcp.server"):
        with pytest.raises(ValueError):
            search_events()
    assert "location" in caplog.text


def _patch_run(monkeypatch):
    calls = []

    def fake_run(transport="stdio", **kwargs):
        calls.append(transport)

    monkeypatch.setattr(server_module.mcp, "run", fake_run)
    return calls


def test_main_defaults_to_streamable_http(monkeypatch):
    monkeypatch.delenv("MCP_TRANSPORT", raising=False)
    calls = _patch_run(monkeypatch)
    server_module.main()
    assert calls == ["streamable-http"]


def test_main_runs_stdio_when_requested(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "stdio")
    calls = _patch_run(monkeypatch)
    server_module.main()
    assert calls == ["stdio"]


def test_main_silences_httpx_request_logging(monkeypatch):
    monkeypatch.delenv("MCP_TRANSPORT", raising=False)
    _patch_run(monkeypatch)
    logging.getLogger("httpx").setLevel(logging.NOTSET)
    server_module.main()
    assert logging.getLogger("httpx").level >= logging.WARNING


def test_search_events_maps_other_status_to_generic_message(monkeypatch):
    monkeypatch.setenv("TICKETMASTER_API_KEY", "KEY")
    request = httpx.Request("GET", DISCOVERY_URL)
    response = httpx.Response(500, request=request)
    _patch_search(
        monkeypatch,
        exc=httpx.HTTPStatusError("500", request=request, response=response),
    )
    with pytest.raises(RuntimeError, match="Ticketmaster API error"):
        search_events(location="Berlin")
