# Ticketmaster Events MCP Server Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Python MCP server exposing a single `search_events` tool that searches the Ticketmaster Discovery API by location (town or lat/long) and time window, returning clean structured events.

**Architecture:** FastMCP server over stdio. Three focused modules: `models.py` (raw JSON → `Event`), `ticketmaster.py` (build query params + HTTP call, no MCP knowledge), `server.py` (pure validation/time-window helpers + the `search_events` tool that orchestrates them). Pure helpers keep the logic unit-testable without network or API key.

**Tech Stack:** Python ≥3.10, `mcp` (FastMCP), `httpx`, `pytest`.

---

## Task 1: Project scaffolding

**Files:**
- Create: `pyproject.toml`
- Create: `ticketmaster_mcp/__init__.py`
- Create: `tests/__init__.py`
- Create: `.env.example`

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "ticketmaster-events-mcp"
version = "0.1.0"
description = "MCP server that searches events and concerts via the Ticketmaster Discovery API"
requires-python = ">=3.10"
dependencies = [
    "mcp>=1.2.0",
    "httpx>=0.27",
]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[project.scripts]
ticketmaster-events-mcp = "ticketmaster_mcp.server:main"

[tool.hatch.build.targets.wheel]
packages = ["ticketmaster_mcp"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 2: Create the package and test markers**

Create `ticketmaster_mcp/__init__.py` with one line:

```python
"""Ticketmaster Events MCP server."""
```

Create `tests/__init__.py` as an empty file (zero bytes).

- [ ] **Step 3: Create `.env.example`**

```bash
# Get a free key at https://developer.ticketmaster.com/
TICKETMASTER_API_KEY=your_api_key_here
```

- [ ] **Step 4: Install the project in editable mode**

Run: `pip install -e ".[dev]"`
Expected: ends with `Successfully installed ... ticketmaster-events-mcp-0.1.0`

- [ ] **Step 5: Verify pytest runs (collects zero tests)**

Run: `pytest -q`
Expected: `no tests ran` (exit code 5) — confirms the toolchain is wired up.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml ticketmaster_mcp/__init__.py tests/__init__.py .env.example
git commit -m "chore: scaffold ticketmaster-events-mcp project"
```

---

## Task 2: Event model and mapping

**Files:**
- Create: `ticketmaster_mcp/models.py`
- Create: `tests/fixtures/sample_response.json`
- Test: `tests/test_models.py`

- [ ] **Step 1: Create the test fixture**

Create `tests/fixtures/sample_response.json`:

```json
{
  "_embedded": {
    "events": [
      {
        "name": "Radiohead Live",
        "url": "https://www.ticketmaster.com/event/radiohead",
        "dates": {
          "start": {
            "localDate": "2026-07-01",
            "localTime": "20:00:00",
            "dateTime": "2026-07-01T18:00:00Z"
          }
        },
        "priceRanges": [
          {"type": "standard", "currency": "EUR", "min": 45.0, "max": 120.0}
        ],
        "_embedded": {
          "venues": [
            {
              "name": "Mercedes-Benz Arena",
              "city": {"name": "Berlin"},
              "country": {"name": "Germany", "countryCode": "DE"}
            }
          ]
        }
      },
      {
        "name": "Open Air Festival",
        "url": "https://www.ticketmaster.com/event/openair",
        "dates": {"start": {"localDate": "2026-07-05"}},
        "_embedded": {
          "venues": [
            {
              "name": "Tempelhof Field",
              "city": {"name": "Berlin"},
              "country": {"name": "Germany", "countryCode": "DE"}
            }
          ]
        }
      }
    ]
  }
}
```

- [ ] **Step 2: Write the failing tests**

Create `tests/test_models.py`:

```python
import json
from pathlib import Path

from ticketmaster_mcp.models import Event, event_from_raw

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "sample_response.json").read_text()
)
EVENTS = FIXTURE["_embedded"]["events"]


def test_maps_full_event():
    event = event_from_raw(EVENTS[0])
    assert event == Event(
        name="Radiohead Live",
        date="2026-07-01T20:00:00",
        venue="Mercedes-Benz Arena",
        town="Berlin",
        country="Germany",
        url="https://www.ticketmaster.com/event/radiohead",
        price_range="45.0-120.0 EUR",
    )


def test_maps_event_without_time_or_price():
    event = event_from_raw(EVENTS[1])
    assert event.date == "2026-07-05"
    assert event.price_range is None


def test_handles_missing_venue():
    event = event_from_raw({"name": "Mystery Show"})
    assert event.venue is None
    assert event.town is None
    assert event.country is None


def test_handles_missing_name():
    event = event_from_raw({})
    assert event.name == "Unknown event"


def test_falls_back_to_datetime_when_no_local_date():
    raw = {"name": "X", "dates": {"start": {"dateTime": "2026-08-01T10:00:00Z"}}}
    assert event_from_raw(raw).date == "2026-08-01T10:00:00Z"
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ticketmaster_mcp.models'`

- [ ] **Step 4: Write the implementation**

Create `ticketmaster_mcp/models.py`:

```python
"""Map raw Ticketmaster Discovery API events into a clean Event shape."""

from dataclasses import dataclass


@dataclass
class Event:
    name: str
    date: str | None
    venue: str | None
    town: str | None
    country: str | None
    url: str | None
    price_range: str | None


def _extract_date(raw: dict) -> str | None:
    start = raw.get("dates", {}).get("start", {})
    local_date = start.get("localDate")
    local_time = start.get("localTime")
    if local_date and local_time:
        return f"{local_date}T{local_time}"
    if local_date:
        return local_date
    return start.get("dateTime")


def _extract_venue(raw: dict) -> tuple[str | None, str | None, str | None]:
    venues = raw.get("_embedded", {}).get("venues", [])
    if not venues:
        return None, None, None
    venue = venues[0]
    name = venue.get("name")
    town = venue.get("city", {}).get("name")
    country = venue.get("country", {}).get("name")
    return name, town, country


def _extract_price(raw: dict) -> str | None:
    ranges = raw.get("priceRanges")
    if not ranges:
        return None
    pr = ranges[0]
    low = pr.get("min")
    high = pr.get("max")
    currency = pr.get("currency", "")
    if low is None and high is None:
        return None
    return f"{low}-{high} {currency}".strip()


def event_from_raw(raw: dict) -> Event:
    venue, town, country = _extract_venue(raw)
    return Event(
        name=raw.get("name", "Unknown event"),
        date=_extract_date(raw),
        venue=venue,
        town=town,
        country=country,
        url=raw.get("url"),
        price_range=_extract_price(raw),
    )
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_models.py -v`
Expected: 5 passed

- [ ] **Step 6: Commit**

```bash
git add ticketmaster_mcp/models.py tests/test_models.py tests/fixtures/sample_response.json
git commit -m "feat: add Event model and Ticketmaster JSON mapping"
```

---

## Task 3: Ticketmaster query-parameter builder

**Files:**
- Create: `ticketmaster_mcp/ticketmaster.py`
- Test: `tests/test_ticketmaster.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_ticketmaster.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_ticketmaster.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ticketmaster_mcp.ticketmaster'`

- [ ] **Step 3: Write the implementation**

Create `ticketmaster_mcp/ticketmaster.py`:

```python
"""Ticketmaster Discovery API client: build query params and perform the GET."""

import httpx

DISCOVERY_URL = "https://app.ticketmaster.com/discovery/v2/events.json"


def build_params(
    *,
    api_key: str,
    location: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    radius_km: int = 50,
    start_datetime: str | None = None,
    end_datetime: str | None = None,
    category: str = "music",
    keyword: str | None = None,
    limit: int = 20,
) -> dict:
    params: dict = {
        "apikey": api_key,
        "size": limit,
        "sort": "date,asc",
        "unit": "km",
        "radius": radius_km,
    }
    if latitude is not None and longitude is not None:
        params["latlong"] = f"{latitude},{longitude}"
    elif location:
        params["city"] = location
    if start_datetime:
        params["startDateTime"] = start_datetime
    if end_datetime:
        params["endDateTime"] = end_datetime
    if category:
        params["classificationName"] = category
    if keyword:
        params["keyword"] = keyword
    return params


def search(params: dict, transport: httpx.BaseTransport | None = None) -> dict:
    """GET the Discovery API and return parsed JSON. Raises httpx errors."""
    with httpx.Client(timeout=10.0, transport=transport) as client:
        response = client.get(DISCOVERY_URL, params=params)
        response.raise_for_status()
        return response.json()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_ticketmaster.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add ticketmaster_mcp/ticketmaster.py tests/test_ticketmaster.py
git commit -m "feat: add Ticketmaster query-param builder and search client"
```

---

## Task 4: Verify the HTTP `search` function with a mock transport

**Files:**
- Test: `tests/test_ticketmaster.py` (append)

- [ ] **Step 1: Append the failing tests**

Add to the bottom of `tests/test_ticketmaster.py`:

```python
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


def test_search_raises_on_http_error_status():
    def handler(request):
        return httpx.Response(401, json={"fault": "bad key"})

    with pytest.raises(httpx.HTTPStatusError):
        search({"apikey": "bad"}, transport=httpx.MockTransport(handler))
```

- [ ] **Step 2: Run tests to verify they pass**

These exercise code written in Task 3, so they should pass immediately.

Run: `pytest tests/test_ticketmaster.py -v`
Expected: 9 passed

- [ ] **Step 3: Commit**

```bash
git add tests/test_ticketmaster.py
git commit -m "test: cover Ticketmaster search HTTP call with mock transport"
```

---

## Task 5: Server pure helpers (validation, time window, UTC formatting)

**Files:**
- Create: `ticketmaster_mcp/server.py`
- Test: `tests/test_server.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_server.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_server.py -v`
Expected: FAIL with `ImportError: cannot import name 'resolve_window'` (module doesn't exist yet)

- [ ] **Step 3: Write the implementation**

Create `ticketmaster_mcp/server.py`:

```python
"""FastMCP server exposing the search_events tool over stdio."""

import os
from datetime import date, timedelta

import httpx
from mcp.server.fastmcp import FastMCP

from .models import event_from_raw
from .ticketmaster import build_params, search

mcp = FastMCP("ticketmaster-events")


def validate_location(
    location: str | None, latitude: float | None, longitude: float | None
) -> None:
    if latitude is None and longitude is None:
        if not location:
            raise ValueError(
                "Provide a location (town/city) or both latitude and longitude."
            )
        return
    if latitude is None:
        raise ValueError("latitude is required when longitude is given.")
    if longitude is None:
        raise ValueError("longitude is required when latitude is given.")


def resolve_window(
    start_date: str | None, end_date: str | None, days_ahead: int | None
) -> tuple[str, str | None]:
    start = start_date or date.today().isoformat()
    if end_date:
        return start, end_date
    if days_ahead is not None:
        end = (date.fromisoformat(start) + timedelta(days=days_ahead)).isoformat()
        return start, end
    return start, None


def to_utc(iso_date: str, end_of_day: bool = False) -> str:
    clock = "23:59:59" if end_of_day else "00:00:00"
    return f"{iso_date}T{clock}Z"


def main() -> None:
    mcp.run()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_server.py -v`
Expected: 8 passed

- [ ] **Step 5: Commit**

```bash
git add ticketmaster_mcp/server.py tests/test_server.py
git commit -m "feat: add server validation, time-window, and UTC helpers"
```

---

## Task 6: The `search_events` tool (orchestration + error handling)

**Files:**
- Modify: `ticketmaster_mcp/server.py` (add the tool)
- Test: `tests/test_server.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_server.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_server.py -v`
Expected: FAIL with `ImportError: cannot import name 'search_events'`

- [ ] **Step 3: Add the tool to `server.py`**

Insert this block in `ticketmaster_mcp/server.py` immediately **before** the `def main()` line. Also add `from dataclasses import asdict` to the imports at the top of the file:

```python
@mcp.tool()
def search_events(
    location: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    radius_km: int = 50,
    start_date: str | None = None,
    end_date: str | None = None,
    days_ahead: int | None = None,
    category: str = "music",
    keyword: str | None = None,
    limit: int = 20,
) -> dict:
    """Search events/concerts by location and time window.

    Provide either `location` (a town/city) or both `latitude` and `longitude`.
    `radius_km` applies to the search area (default 50 km). The time window
    defaults to starting today; pass `days_ahead` (e.g. 30) or an explicit
    `end_date` (ISO YYYY-MM-DD). `category` defaults to "music"; override it for
    other segments (e.g. "sports", "theatre"). `keyword` filters by free text.
    """
    api_key = os.environ.get("TICKETMASTER_API_KEY")
    if not api_key:
        raise ValueError(
            "TICKETMASTER_API_KEY is not set. Get a free key at "
            "https://developer.ticketmaster.com/ and export it."
        )

    validate_location(location, latitude, longitude)
    start, end = resolve_window(start_date, end_date, days_ahead)

    params = build_params(
        api_key=api_key,
        location=location,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        start_datetime=to_utc(start),
        end_datetime=to_utc(end, end_of_day=True) if end else None,
        category=category,
        keyword=keyword,
        limit=limit,
    )

    try:
        data = search(params)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code == 401:
            raise RuntimeError(
                "Ticketmaster rejected the API key (401). Check TICKETMASTER_API_KEY."
            )
        if code == 429:
            raise RuntimeError(
                "Ticketmaster rate limit reached (429). Try again later."
            )
        raise RuntimeError(f"Ticketmaster API error ({code}).")
    except httpx.RequestError as exc:
        raise RuntimeError(
            f"Could not reach Ticketmaster ({exc.__class__.__name__})."
        )

    raw_events = data.get("_embedded", {}).get("events", [])
    events = [asdict(event_from_raw(e)) for e in raw_events]
    if not events:
        return {"events": [], "note": "no events found for these criteria"}
    return {"events": events, "count": len(events)}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_server.py -v`
Expected: 14 passed (8 from Task 5 + 6 new)

- [ ] **Step 5: Run the full unit suite**

Run: `pytest -q -k "not integration"`
Expected: all tests pass (models + ticketmaster + server)

- [ ] **Step 6: Commit**

```bash
git add ticketmaster_mcp/server.py tests/test_server.py
git commit -m "feat: add search_events tool with validation and error handling"
```

---

## Task 7: Entry point smoke check

**Files:**
- (No new files — verifies the console script and stdio startup.)

- [ ] **Step 1: Confirm the console script is importable**

Run: `python -c "from ticketmaster_mcp.server import main, search_events; print('ok')"`
Expected: prints `ok`

- [ ] **Step 2: Confirm the server boots over stdio and shuts down cleanly**

Run: `TICKETMASTER_API_KEY=dummy timeout 2 ticketmaster-events-mcp < /dev/null; echo "exit=$?"`
Expected: no traceback; `exit=124` (the `timeout` killed an idle, healthy server waiting on stdin). Any Python traceback is a failure.

- [ ] **Step 3: Commit (only if anything changed)**

Nothing should have changed. If `git status` is clean, skip. Otherwise:

```bash
git add -A
git commit -m "chore: verify stdio entry point boots"
```

---

## Task 8: Integration tests against the live API (gated)

**Files:**
- Test: `tests/test_integration.py`

- [ ] **Step 1: Write the integration tests**

Create `tests/test_integration.py`:

```python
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
```

- [ ] **Step 2: Verify they SKIP without a key**

Run: `pytest tests/test_integration.py -v`
Expected: 3 skipped (reason: requires a real TICKETMASTER_API_KEY)

- [ ] **Step 3: Verify they PASS with a real key**

Run: `TICKETMASTER_API_KEY=<your real key> pytest tests/test_integration.py -v`
Expected: 3 passed. (Note: tests 1–2 depend on real listings; if London genuinely has no events in the window, widen `days_ahead` or pick another large city. Test 3 should be stable.)

- [ ] **Step 4: Commit**

```bash
git add tests/test_integration.py
git commit -m "test: add gated live integration tests for Ticketmaster search"
```

---

## Task 9: README and final verification

**Files:**
- Create: `README.md`

- [ ] **Step 1: Write the README**

Create `README.md`:

````markdown
# Ticketmaster Events MCP Server

An MCP server that searches events and concerts via the
[Ticketmaster Discovery API](https://developer.ticketmaster.com/) by location
(town or latitude/longitude) and time window.

## Setup

```bash
pip install -e ".[dev]"
export TICKETMASTER_API_KEY=your_key   # free key from developer.ticketmaster.com
```

## Run

```bash
ticketmaster-events-mcp
```

The server speaks MCP over stdio. Register it with your MCP client, e.g.:

```json
{
  "mcpServers": {
    "ticketmaster-events": {
      "command": "ticketmaster-events-mcp",
      "env": { "TICKETMASTER_API_KEY": "your_key" }
    }
  }
}
```

## Tool: `search_events`

Provide either `location` or both `latitude` and `longitude`.

| Parameter   | Type  | Default   | Notes                                            |
|-------------|-------|-----------|--------------------------------------------------|
| `location`  | str   | —         | Town/city, e.g. "Berlin" or "Austin, TX"         |
| `latitude`  | float | —         | Use together with `longitude`                    |
| `longitude` | float | —         | Use together with `latitude`                     |
| `radius_km` | int   | 50        | Search radius in kilometers                      |
| `start_date`| str   | today     | ISO `YYYY-MM-DD`                                  |
| `end_date`  | str   | —         | ISO `YYYY-MM-DD`                                  |
| `days_ahead`| int   | —         | Convenience: sets `end_date` to start + N days   |
| `category`  | str   | `music`   | Segment, e.g. "music", "sports", "theatre"       |
| `keyword`   | str   | —         | Free-text filter (artist, festival, …)           |
| `limit`     | int   | 20        | Max events returned                              |

Returns `{ "events": [...], "count": N }`, or `{ "events": [], "note": "..." }`
when nothing matches. Each event has: `name`, `date`, `venue`, `town`,
`country`, `url`, `price_range`.

## Tests

```bash
pytest -q -k "not integration"   # unit tests, no network
TICKETMASTER_API_KEY=<key> pytest tests/test_integration.py   # live tests
```
````

- [ ] **Step 2: Run the full unit suite one last time**

Run: `pytest -q -k "not integration"`
Expected: all unit tests pass (models: 5, ticketmaster: 9, server: 14).

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: add README with setup, tool reference, and test instructions"
```

---

## Self-Review Notes

- **Spec coverage:** Summary/Goals → Task 6 tool; Data source & endpoint → Task 3; three-module architecture → Tasks 2/3/5–6; tool interface (all 10 params incl. `radius_km` in km) → Tasks 3 & 6; Event fields → Task 2; data flow (validate → window → params → search → map) → Tasks 5/6; configuration (`TICKETMASTER_API_KEY`, fail fast, `.env.example`, README) → Tasks 1/6/9; error handling (invalid location, missing key, 401/429/5xx, zero results, network/timeout) → Task 6 tests & impl; unit tests → Tasks 2/3/4/5/6; required (>1) gated integration tests → Task 8 (3 tests).
- **Type consistency:** `build_params`, `search`, `event_from_raw`, `validate_location`, `resolve_window`, `to_utc`, `search_events`, and `Event` field names are used identically across tasks. `search` keeps its `transport` parameter so Task 4's mock-transport tests and Task 6's monkeypatch share one signature.
- **No placeholders:** every code/command step is concrete.
