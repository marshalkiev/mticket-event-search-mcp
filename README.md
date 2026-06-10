# Ticketmaster Events MCP Server

An MCP server that searches events and concerts via the
[Ticketmaster Discovery API](https://developer.ticketmaster.com/) by location
(town or latitude/longitude) and time window, with an optional PostgreSQL
cache so repeat searches are served from the database instead of the API.

## Quickstart (Docker)

```bash
cp .env.example .env        # put your TICKETMASTER_API_KEY in .env
docker compose up --build
```

This starts three services: `postgres` (PostgreSQL 16 with a persistent
volume), `migrate` (one-shot `alembic upgrade head`, gates server startup),
and `server` (the MCP server over streamable HTTP). Connect your MCP client
to:

```
http://localhost:8000/mcp
```

Use `MCP_PORT=8800 docker compose up` to publish on a different host port.

## Local setup (no Docker)

```bash
pip install -e ".[dev]"
export TICKETMASTER_API_KEY=your_key   # free key from developer.ticketmaster.com
ticketmaster-events-mcp                # streamable HTTP on 127.0.0.1:8000
```

Without `DATABASE_URL`, caching is disabled and the server proxies the API
directly. To run the legacy stdio transport (per-session, launched by the
client):

```json
{
  "mcpServers": {
    "ticketmaster-events": {
      "command": "ticketmaster-events-mcp",
      "env": { "TICKETMASTER_API_KEY": "your_key", "MCP_TRANSPORT": "stdio" }
    }
  }
}
```

## Connect from Claude chat

There are two ways to use this server from Claude, depending on where Claude
runs.

### Claude.ai (web) — custom connector

Claude.ai connects to custom connectors **from Anthropic's servers**, so it
cannot reach `http://localhost:8000/mcp`. The server must be reachable on a
public HTTPS URL. Custom connectors require a paid Claude plan (Pro or higher).

1. Start the stack: `docker compose up --build` (server listens on port 8000).
2. Expose it publicly — either deploy the compose stack on a host with a
   public domain, or tunnel your local instance for testing:

   ```bash
   # ngrok
   ngrok http 8000
   # or cloudflared (no account needed for quick tunnels)
   cloudflared tunnel --url http://localhost:8000
   ```

   Either prints a public URL like `https://<random>.ngrok-free.app`.
3. In Claude.ai: **Settings → Connectors → Add custom connector**.
4. Name it (e.g. `Ticketmaster Events`) and set the URL to your public URL
   plus the MCP path:

   ```
   https://<your-public-host>/mcp
   ```

5. Save, then in a new chat open the search-and-tools menu and enable the
   connector. Ask something like *"What concerts are in Berlin this month?"*
   — Claude will call `search_events`.

Note: this server has no authentication. A tunnel URL is unguessable but
public — fine for trying it out, but don't leave it running unattended, and
put it behind OAuth/a reverse proxy before any real deployment.

### Claude Desktop — run locally over stdio

Claude Desktop launches local MCP servers itself, so no tunnel is needed.
With the package installed (`pip install -e .`), add this to
`claude_desktop_config.json` (**Settings → Developer → Edit Config**):

```json
{
  "mcpServers": {
    "ticketmaster-events": {
      "command": "ticketmaster-events-mcp",
      "env": {
        "TICKETMASTER_API_KEY": "your_key",
        "MCP_TRANSPORT": "stdio"
      }
    }
  }
}
```

Restart Claude Desktop and the `search_events` tool appears in the tools
menu. By default this runs uncached. To share the compose PostgreSQL cache,
first expose its port (add `ports: ["5432:5432"]` to the `postgres` service
in `docker-compose.yml`), then add to the `env` block:

```json
"DATABASE_URL": "postgresql+psycopg://ticketmaster:ticketmaster@localhost:5432/ticketmaster"
```

### Claude Code — HTTP

```bash
docker compose up -d
claude mcp add --transport http ticketmaster-events http://localhost:8000/mcp
```

## Caching

Every `search_events` call is first answered from PostgreSQL when a fresh
cached search with the same normalized parameters exists; otherwise the
Ticketmaster API is queried and the results are stored (events deduplicated
by Ticketmaster id, search results kept in API order).

Freshness is tiered, because Ticketmaster keeps adding events for near-term
dates: searches whose window includes today expire after
`TM_CACHE_TTL_TODAY_MINUTES` (default 15), while future-only windows are
cached for `TM_CACHE_TTL_FUTURE_MINUTES` (default 1440 = 24 h). An expired
search transparently re-fetches from the API and refreshes the cache.
Empty results are cached too. If the database is unreachable, the server
logs a warning and falls back to calling the API directly.

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `TICKETMASTER_API_KEY` | — (required) | Discovery API key |
| `DATABASE_URL` | unset = cache off | e.g. `postgresql+psycopg://user:pass@host:5432/db` |
| `MCP_TRANSPORT` | `streamable-http` | `streamable-http` or `stdio` |
| `MCP_HOST` / `MCP_PORT` | `127.0.0.1` / `8000` | HTTP listener (compose uses `0.0.0.0`) |
| `TM_CACHE_TTL_TODAY_MINUTES` | `15` | TTL for windows that include today |
| `TM_CACHE_TTL_FUTURE_MINUTES` | `1440` | TTL for future-only windows |
| `LOG_LEVEL` | `INFO` | Python log level (`DEBUG`, `INFO`, `WARNING`, ...) |

## Logging

Every `search_events` call logs its arguments, the cache outcome (disabled /
hit / miss), the outgoing Ticketmaster request (API key redacted), the
response status and timing, and any failure (HTTP status plus response body,
or the network error class) before it is reported to the client.

The SDK line `Terminating session: None` is normal: the server runs the
streamable-HTTP transport in stateless mode, so each request gets a throwaway
session (id `None`) that is torn down after the response. A connection that
only shows `ListToolsRequest` / `ListPromptsRequest` means the client just
enumerated capabilities — no tool was invoked and Ticketmaster was never
contacted.

## Migrations

Schema is managed by Alembic (`migrations/`). docker-compose runs them
automatically; manually:

```bash
DATABASE_URL=postgresql+psycopg://... alembic upgrade head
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
`country`, `url`, `price_range`, `tm_id` (Ticketmaster event id).

## Tests

```bash
pytest -q -k "not integration"   # unit tests, no network or database

# cache repository against a real PostgreSQL (schema is created by the tests):
docker run -d --rm --name tm-test-pg -p 5434:5432 -e POSTGRES_PASSWORD=x postgres:16
TM_TEST_DATABASE_URL=postgresql+psycopg://postgres:x@localhost:5434/postgres \
  pytest tests/test_cache_integration.py -v

# live Ticketmaster API:
TICKETMASTER_API_KEY=<key> pytest tests/test_integration.py
```
