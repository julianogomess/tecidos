import datetime as dt

from atendimento_tecidos.prompts.v1.identify_intent import get_system_prompt
from atendimento_tecidos.utils.dates import parse_datetime, to_js_iso


def test_to_js_iso_format():
    value = dt.datetime(2026, 12, 5, 11, 0, 0, 123456, tzinfo=dt.timezone.utc)
    assert to_js_iso(value) == "2026-12-05T11:00:00.123Z"


def test_parse_datetime_naive_is_utc():
    assert parse_datetime("2026-12-05T11:00:00") == dt.datetime(2026, 12, 5, 11, tzinfo=dt.timezone.utc)


def test_current_date_in_prompt_uses_js_format():
    import json
    import re

    current = json.loads(get_system_prompt([]))["current_date"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", current)
