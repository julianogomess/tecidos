import datetime as dt


def to_utc(value: dt.datetime) -> dt.datetime:
    """Aware UTC datetime; naive values are taken as UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone.utc)


def to_js_iso(value: dt.datetime) -> str:
    """Serialize like JS toISOString: 2026-12-05T11:00:00.000Z"""
    utc = to_utc(value)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"
