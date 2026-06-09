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
