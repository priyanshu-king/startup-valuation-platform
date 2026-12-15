"""Timestamps leave the API as explicit UTC.

The database stores ``created_at``/``updated_at`` as naive UTC (``func.now()``
on SQLite). Serialised without an offset (``2026-12-12T20:55:00``) a browser
reads them as *local* time, so a record saved after 18:30 UTC shows the
previous day in India. These helpers attach UTC on the way out — stored
values are never changed — and browsers then convert to the viewer's timezone.
"""

from datetime import date, datetime, timezone
from typing import Annotated

from pydantic import AfterValidator


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def iso_utc(value: datetime | date | None) -> str | None:
    """ISO 8601 with a UTC offset for datetimes; plain dates stay calendar dates."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return as_utc(value).isoformat()
    return value.isoformat()


UTCDateTime = Annotated[datetime, AfterValidator(as_utc)]
