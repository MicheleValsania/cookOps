"""
Kitchen dates and times. The server runs in UTC (settings.TIME_ZONE); the kitchens are in France. Every
date a cook reads or that goes in a register (preparation day, use-by countdown, lot number, reading time,
"today") is a French date: a reading at 00:30 in Ramatuelle belongs to that day, not to the day before.

One place for it; all sites are in France today. A per-site time zone would replace KITCHEN_TZ here.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

KITCHEN_TZ = ZoneInfo("Europe/Paris")


def kitchen_now() -> datetime:
    return timezone.localtime(timezone.now(), KITCHEN_TZ)


def kitchen_today() -> date:
    return kitchen_now().date()


def kitchen_localtime(value: datetime) -> datetime:
    """An aware time in French time; a naive one is returned as it is."""
    return timezone.localtime(value, KITCHEN_TZ) if timezone.is_aware(value) else value


def kitchen_day_start(day: date) -> datetime:
    """00:00 French time of ``day``, as an aware time (for range filters on a French day)."""
    return datetime.combine(day, time.min, tzinfo=KITCHEN_TZ)


def kitchen_day_end(day: date) -> datetime:
    """00:00 French time of the next day: filter with ``< kitchen_day_end(day)``."""
    return kitchen_day_start(day + timedelta(days=1))
