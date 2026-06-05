# Ticketmaster Events MCP Server — Design

**Date:** 2026-06-05
**Status:** Approved (design phase)

## Summary

An MCP server that lets an LLM search for events and concerts by **location**
(town/city, or latitude+longitude) within a **time window** (e.g. the next 30
days) and returns a structured list of events, each with date, venue, and town.

## Background / data source decision

The original idea named the **Bandsintown API**. Investigation showed
Bandsintown's free, self-serve public API is **artist-centric**: its documented
endpoint is `https://rest.bandsintown.com/artists/{artist}/events/` — you query
events *for a named artist*. True location-based event *discovery* ("what's
happening near this town in the next 30 days?") lives in Bandsintown's
**Partner API**, which requires applying for and being granted partner access.
That does not fit a self-serve project.

We therefore build on the **Ticketmaster Discovery API**, which provides exactly
the required capability behind a **free, instant, self-serve API key**:

- Location search by `city`, by `latlong` + `radius` (with `unit=km`), or postal code
- Time-window filtering via `startDateTime` / `endDateTime`
- Category/genre filtering via `classificationName` (e.g. `music`)
- Responses map cleanly to the desired output (event name, date, venue, city)

Endpoint: `GET https://app.ticketmaster.com/discovery/v2/events.json`

## Goals

- One tool that searches events by location + time window.
- Default to music/concerts, but allow broadening to other categories.
- Return clean, structured events with the required fields.

## Non-goals

- No Bandsintown integration (artist-centric, wrong fit).
- No multi-source aggregation. Single data source (Ticketmaster).
- No caching layer, database, or persistence.
- No UI — this is a backend MCP server only.

## Tech stack

- **Language/runtime:** Python
- **MCP framework:** official `mcp` SDK / FastMCP, **stdio** transport
- **HTTP client:** `httpx`
- **Testing:** `pytest`

## Architecture & components

A small server split into three focused, independently testable modules:

- **`server.py`** — defines the MCP server and the `search_events` tool. Thin
  layer: validates inputs, resolves the time window, calls the client, formats
  the response. Contains no Ticketmaster-specific URL/param knowledge beyond
  orchestration.
- **`ticketmaster.py`** — API client. Builds the Discovery API query params,
  performs the HTTP GET via `httpx`, returns parsed JSON. Knows nothing about
  MCP. Independently testable.
- **`models.py`** — an `Event` dataclass plus a mapping function that converts a
  raw Ticketmaster event JSON object into a clean `Event`.

This split isolates Ticketmaster-specific logic from MCP plumbing, so the data
source or mapping can be tested/changed without touching the server layer.

## Tool interface

Single tool — `search_events` — keeps the surface simple for the calling LLM.

```
search_events(
    location:     str | None    # town/city, e.g. "Berlin" or "Austin, TX"
    latitude:     float | None  # alternative to location (used with longitude)
    longitude:    float | None  # used together with latitude
    radius_km:    int = 50      # applies to lat/long or city search; sent as unit=km
    start_date:   str | None    # ISO date; defaults to today
    end_date:     str | None    # ISO date
    days_ahead:   int | None    # convenience: "next N days" -> sets end_date
    category:     str = "music" # genre/segment; e.g. "music", "sports", "theatre"
    keyword:      str | None    # free-text filter, e.g. an artist or festival name
    limit:        int = 20      # max events returned
) -> list[Event]
```

### Returned `Event` fields

Required: **name**, **date/time**, **venue name**, **town/city**.
Additional (free in the response, useful): **country**, **Ticketmaster URL**,
**price range** (when available).

## Data flow

```
LLM calls search_events(location="Berlin", days_ahead=30, category="music")
        |
        v
server.py — validate inputs:
   - require at least one of {location} or {latitude+longitude}
   - latitude and longitude must come as a pair
   - resolve time window: start_date = start_date or today;
     if days_ahead set -> end_date = start + days_ahead
   - convert dates to Ticketmaster UTC datetime format (YYYY-MM-DDTHH:MM:SSZ)
        |
        v
ticketmaster.py — build query params:
   - city=<location>  OR  latlong=<lat,long> + radius=<km> + unit=km
   - startDateTime / endDateTime
   - classificationName=<category>, keyword=<keyword>
   - size=<limit>, sort=date,asc, apikey=<key>
   - GET https://app.ticketmaster.com/discovery/v2/events.json
        |
        v
models.py — map each _embedded.events[] -> Event(name, date, venue, town,
            country, url, price_range)
        |
        v
server.py — return list[Event] (structured) to the LLM
```

## Configuration

- API key read from env var **`TICKETMASTER_API_KEY`**.
- Server fails fast with a clear, actionable error if the key is missing.
- No other configuration required. Documented in README and `.env.example`.

## Error handling

- **Invalid location args** (neither location nor lat/long given, or only one of
  lat/long) -> clear validation error returned to the caller; no API call made.
- **Missing API key** -> fail fast with an actionable message.
- **API errors** (401 bad key, 429 rate-limit, 5xx) -> caught and returned as a
  concise human-readable message, not a raw stack trace.
- **Zero results** -> return an empty list with a short note ("no events found
  for these criteria"); not treated as an error.
- **Network/timeout** -> `httpx` timeout (~10s), caught and reported clearly.

## Testing

### Unit tests (no live calls; use saved JSON fixtures)
- `models.py`: raw Ticketmaster JSON -> `Event`, including missing-field cases
  (no price range, venue TBA, missing city).
- `ticketmaster.py`: query-parameter building for each location mode and filter.
- Tool validation: location-required rule, lat/long pairing rule, time-window
  resolution (`start_date` default, `days_ahead` -> `end_date`).

### Integration tests (REQUIRED — more than one; gated behind real API key)
Run against the live Ticketmaster Discovery API, skipped automatically when
`TICKETMASTER_API_KEY` is not set. At minimum:
1. **City search** — e.g. events in a major city for the next 30 days returns a
   non-empty, well-formed list.
2. **Lat/long + radius search** — coordinates + `radius_km` returns events and
   respects the radius.
3. **Date-window / empty-result case** — a narrow or unlikely query returns an
   empty list cleanly (no error), exercising the zero-results path end to end.

## Open questions

None at design time.
