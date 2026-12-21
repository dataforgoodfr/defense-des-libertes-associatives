"""Dates et heures UTC : format des colonnes de la base
(« AAAA-MM-JJ HH:MM:SS ») et format ISO des journaux CSV."""

from datetime import UTC, datetime


def maintenant():
    """Date et heure courantes, en UTC."""
    return datetime.now(UTC)


def iso(dt):
    """« 2026-12-04T10:00:00+00:00 » (journaux CSV)."""
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def date_sql(dt):
    """« 2026-12-04 10:00:00 » (colonnes *_utc de la base)."""
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
