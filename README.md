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
