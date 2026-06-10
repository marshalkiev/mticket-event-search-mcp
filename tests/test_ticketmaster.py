from ticketmaster_mcp.ticketmaster import build_params


def _base(**overrides):
    params = dict(api_key="KEY", limit=20, radius_km=50, category="music")
    params.update(overrides)
    return build_params(**params)


def test_city_mode_sets_city_not_latlong():
    params = _base(location="Berlin")
    assert params["city"] == "Berlin"
    assert "latlong" not in params


def test_latlong_mode_sets_latlong_not_city():
    params = _base(latitude=52.52, longitude=13.405)
    assert params["latlong"] == "52.52,13.405"
    assert "city" not in params


def test_latlong_takes_precedence_over_location():
    params = _base(location="Berlin", latitude=52.52, longitude=13.405)
    assert params["latlong"] == "52.52,13.405"
    assert "city" not in params


def test_radius_uses_kilometers():
    params = _base(location="Berlin", radius_km=50)
    assert params["radius"] == 50
    assert params["unit"] == "km"


def test_constant_params():
    params = _base(location="Berlin")
    assert params["apikey"] == "KEY"
    assert params["size"] == 20
    assert params["sort"] == "date,asc"
    assert params["classificationName"] == "music"


def test_keyword_included_only_when_present():
    assert "keyword" not in _base(location="Berlin")
    assert _base(location="Berlin", keyword="jazz")["keyword"] == "jazz"


def test_date_window_included_when_present():
    params = _base(
        location="Berlin",
        start_datetime="2026-07-01T00:00:00Z",
        end_datetime="2026-07-31T23:59:59Z",
    )
    assert params["startDateTime"] == "2026-07-01T00:00:00Z"
    assert params["endDateTime"] == "2026-07-31T23:59:59Z"


import httpx
import pytest

from ticketmaster_mcp.ticketmaster import DISCOVERY_URL, search


def test_search_hits_discovery_endpoint_and_returns_json():
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        return httpx.Response(200, json={"_embedded": {"events": []}})

    data = search({"apikey": "x", "city": "Berlin"}, transport=httpx.MockTransport(handler))

    assert data == {"_embedded": {"events": []}}
    assert captured["url"].startswith(DISCOVERY_URL)
    assert "city=Berlin" in captured["url"]


def test_search_logs_request_and_response_without_api_key(caplog):
    import logging

    def handler(request):
        return httpx.Response(200, json={"_embedded": {"events": []}})

    with caplog.at_level(logging.INFO, logger="ticketmaster_mcp.ticketmaster"):
        search(
            {"apikey": "secret-key", "city": "Berlin"},
            transport=httpx.MockTransport(handler),
        )
    text = "\n".join(
        r.getMessage()
        for r in caplog.records
        if r.name == "ticketmaster_mcp.ticketmaster"
    )
    assert "secret-key" not in text
    assert "city" in text
    assert "200" in text


def test_search_raises_on_http_error_status():
    def handler(request):
        return httpx.Response(401, json={"fault": "bad key"})

    with pytest.raises(httpx.HTTPStatusError):
        search({"apikey": "bad"}, transport=httpx.MockTransport(handler))
