"""UTC timestamps and half-open intervals [start, end)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

UTC = timezone.utc


class TimestampError(ValueError):
    pass


def parse_ts(value: str | datetime) -> datetime:
    """Parse an ISO-8601 instant and normalise to UTC. Naive timestamps are rejected, never guessed."""
    if isinstance(value, datetime):
        dt = value
    else:
        if not isinstance(value, str) or not value:
            raise TimestampError("timestamp must be a non-empty ISO-8601 string")
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise TimestampError(f"invalid timestamp {value!r}") from exc
    if dt.tzinfo is None:
        raise TimestampError(f"timestamp {value!r} has no UTC offset")
    return dt.astimezone(UTC)


def fmt_ts(dt: datetime) -> str:
    """Canonical storage form: UTC, microsecond precision, lexicographically sortable."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def norm_ts(value: str | datetime) -> str:
    return fmt_ts(parse_ts(value))


def short_ts(value: str | datetime | None) -> str | None:
    """Display form without redundant zero microseconds."""
    if value is None:
        return None
    dt = parse_ts(value)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt.microsecond == 0 else fmt_ts(dt)


def in_interval(t: str, start: str, end: str | None) -> bool:
    """Half-open membership on canonical strings: start <= t < end (end None = open)."""
    return start <= t and (end is None or t < end)


def overlap(a_start: str, a_end: str | None, b_start: str, b_end: str | None) -> tuple[str, str | None] | None:
    start = max(a_start, b_start)
    ends = [e for e in (a_end, b_end) if e is not None]
    end = min(ends) if ends else None
    if end is not None and start >= end:
        return None
    return start, end


def add_seconds(value: str, seconds: float) -> str:
    return fmt_ts(parse_ts(value) + timedelta(seconds=seconds))


class FixedClock:
    """Injected clock for tests and the deterministic demo."""

    def __init__(self, now: str):
        self._now = parse_ts(now)

    def now(self) -> str:
        return fmt_ts(self._now)

    def set(self, now: str) -> None:
        self._now = parse_ts(now)

    def advance(self, seconds: float) -> str:
        self._now += timedelta(seconds=seconds)
        return self.now()


class SystemClock:
    def now(self) -> str:
        return fmt_ts(datetime.now(UTC))
