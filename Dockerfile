FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY ticketmaster_mcp ./ticketmaster_mcp
RUN pip install --no-cache-dir .

# Not part of the wheel; needed by the one-shot migrate service.
COPY alembic.ini ./
COPY migrations ./migrations

ENV MCP_TRANSPORT=streamable-http \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8000

EXPOSE 8000

CMD ["ticketmaster-events-mcp"]
