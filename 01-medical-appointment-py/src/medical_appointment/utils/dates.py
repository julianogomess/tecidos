import datetime as dt


def to_utc(value: dt.datetime) -> dt.datetime:
    """Aware UTC datetime; naive values are taken as UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone.utc)


def parse_datetime(value: str) -> dt.datetime:
    """Parse an ISO string (Z/offset/naive) into an aware UTC datetime. Naive means UTC."""
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    return to_utc(dt.datetime.fromisoformat(text))


def to_js_iso(value: dt.datetime) -> str:
    """Serialize like JS toISOString: 2026-12-05T11:00:00.000Z"""
    utc = to_utc(value)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"
