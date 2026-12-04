"""Central configuration for the simulated platform."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

REFERENCE_NOW = datetime(2026, 12, 4, 12, 0, 0, tzinfo=UTC)
FRESHNESS_WINDOW_HOURS = 48
DEFAULT_ROW_LIMIT = 10
MAX_REQUIRED_QTY = 1_000_000

CATALOG_NAME = "sales"
GOLD_SCHEMA = "gold"


def fresh_before(now: datetime | None = None) -> str:
    moment = now or REFERENCE_NOW
    cutoff = moment - timedelta(hours=FRESHNESS_WINDOW_HOURS)
    return cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")


def iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
