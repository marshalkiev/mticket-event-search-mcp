"""PostgreSQL engine factory and SQLAlchemy Core schema for the cache."""

import os

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    create_engine,
    func,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

events = Table(
    "events",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("tm_id", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("date", Text),
    Column("venue", Text),
    Column("town", Text),
    Column("country", Text),
    Column("url", Text),
    Column("price_range", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

searches = Table(
    "searches",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("fingerprint", Text, nullable=False, unique=True),
    Column("location", Text),
    Column("latitude", Float),
    Column("longitude", Float),
    Column("radius_km", Integer, nullable=False),
    Column("start_date", Date, nullable=False),
    Column("end_date", Date),
    Column("category", Text),
    Column("keyword", Text),
    Column("result_limit", Integer, nullable=False),
    Column("note", Text),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)

search_events = Table(
    "search_events",
    metadata,
    Column(
        "search_id",
        BigInteger,
        ForeignKey("searches.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "event_id",
        BigInteger,
        ForeignKey("events.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("position", Integer, nullable=False),
    Index("ix_search_events_order", "search_id", "position"),
)

_engine: Engine | None = None


def normalize_db_url(url: str) -> str:
    """Force the psycopg (v3) driver; bare postgres schemes select psycopg2."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def get_engine() -> Engine | None:
    """Lazy singleton engine, or None when DATABASE_URL is unset (cache off)."""
    global _engine
    if _engine is not None:
        return _engine
    url = os.environ.get("DATABASE_URL")
    if not url:
        return None
    _engine = create_engine(normalize_db_url(url), pool_pre_ping=True)
    return _engine


def reset_engine() -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None
