import json

import pytest
from fastapi.testclient import TestClient

from atendimento_tecidos.report import area_for, build_report, parse_junit
from atendimento_tecidos.scenarios import DEMO_SCENARIOS, evaluate_checks, resolve_path
from atendimento_tecidos.server import create_app


class _Graph:
    async def ainvoke(self, state):  # pragma: no cover - não usado
        raise AssertionError


def _client(report_path=None) -> TestClient:
    return TestClient(create_app(_Graph(), report_path=report_path))


def test_index_serves_html():
    """GET / devolve a página HTML da demo."""
    r = _client().get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "Tecidos Aurora" in r.text


def test_scenarios_endpoint_lists_five():
    """GET /api/scenarios devolve os 5 cenários de demonstração."""
    r = _client().get("/api/scenarios")
    assert r.status_code == 200
    assert len(r.json()) == 5
    assert r.json() == DEMO_SCENARIOS


def test_report_endpoint_404_when_missing(tmp_path):
    """GET /api/test-report responde 404 com instrução quando o relatório não existe."""
    r = _client(tmp_path / "nao-existe.json").get("/api/test-report")
    assert r.status_code == 404
    assert "uv run python -m atendimento_tecidos.report" in r.json()["error"]


def test_report_endpoint_200_when_present(tmp_path):
    """GET /api/test-report devolve o JSON do relatório quando ele existe."""
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"totals": {"total": 1}}), encoding="utf-8")
    r = _client(path).get("/api/test-report")
    assert r.status_code == 200
    assert r.json() == {"totals": {"total": 1}}


def test_scenarios_have_ids_and_checks():
    """Todo cenário tem id, título, pergunta e checks com op conhecida."""
    ops = {"eq", "startswith", "all_lte", "nonempty", "contains_any"}
    ids = [s["id"] for s in DEMO_SCENARIOS]
    assert len(set(ids)) == len(ids)
    for s in DEMO_SCENARIOS:
        assert s["title"] and s["question"] and s["expectedIntent"]
        assert s["checks"] and all(c["op"] in ops and c["label"] for c in s["checks"])


BODY = {
    "intent": "faq",
    "actionSuccess": True,
    "actionData": {"id": "frete", "protocol": "AUR-0001"},
    "messages": [{"type": "human", "content": "q"}, {"type": "ai", "content": "Fale com o Atendente"}],
}


@pytest.mark.parametrize(
    "check,expected",
    [
        ({"path": "intent", "op": "eq", "value": "faq"}, True),
        ({"path": "intent", "op": "eq", "value": "unknown"}, False),
        ({"path": "actionSuccess", "op": "eq", "value": True}, True),
        ({"path": "actionData.protocol", "op": "startswith", "value": "AUR-"}, True),
        ({"path": "actionData.id", "op": "startswith", "value": "x"}, False),
        ({"path": "lastMessage", "op": "nonempty"}, True),
        ({"path": "actionData.missing", "op": "nonempty"}, False),
        ({"path": "lastMessage", "op": "contains_any", "value": ["atendente", "x"]}, True),
        ({"path": "lastMessage", "op": "contains_any", "value": ["tecido"]}, False),
    ],
)
def test_evaluate_checks_ops(check, expected):
    """evaluate_checks aplica eq, startswith, nonempty e contains_any (aprovando e reprovando)."""
    res = evaluate_checks({"checks": [{"label": "L", **check}]}, BODY)
    assert res[0]["passed"] is expected
    assert res[0]["label"] == "L"
    assert "actual" in res[0]


def test_evaluate_checks_all_lte():
    """all_lte exige lista não vazia com todos os valores abaixo do limite."""
    check = {"label": "L", "path": "actionData[*].pricePerMeter", "op": "all_lte", "value": 60}
    ok = {"actionData": [{"pricePerMeter": 50}, {"pricePerMeter": 60}]}
    bad = {"actionData": [{"pricePerMeter": 50}, {"pricePerMeter": 61}]}
    assert evaluate_checks({"checks": [check]}, ok)[0]["passed"] is True
    assert evaluate_checks({"checks": [check]}, bad)[0]["passed"] is False
    assert evaluate_checks({"checks": [check]}, {"actionData": []})[0]["passed"] is False
    assert evaluate_checks({"checks": [check]}, {})[0]["passed"] is False


def test_resolve_path_last_message_and_missing():
    """resolve_path entende lastMessage e devolve None para caminhos ausentes."""
    assert resolve_path(BODY, "lastMessage") == "Fale com o Atendente"
    assert resolve_path({}, "lastMessage") is None
    assert resolve_path(BODY, "a.b.c") is None


JUNIT = r"""<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="4" time="1.5">
<testcase classname="tests.test_dates" name="test_a" time="0.1"/>
<testcase classname="tests.test_server" name="test_b" time="0.2"><failure message="boom&#10;segunda linha">trace</failure></testcase>
<testcase classname="tests.test_router_e2e" name="test_c[faq]" time="0.0"><skipped message="sem chave"/></testcase>
<testcase classname="tests.test_zzz" name="test_d" time="0.3"/>
</testsuite></testsuites>"""


def test_parse_junit_maps_status_and_areas():
    """O parser de junit classifica status, área e mensagem de falha."""
    tests = parse_junit(JUNIT)
    assert [t["status"] for t in tests] == ["passed", "failed", "skipped", "passed"]
    assert tests[1]["message"] == "boom"
    assert tests[0]["durationSeconds"] == 0.1
    assert [t["area"] for t in tests] == ["Utilitários", "Servidor e grafo", "Modelo real (e2e)", "Outros"]
    assert area_for("tests.test_data_services") == "Dados da loja"


def test_build_report_groups_totals_and_docstrings():
    """build_report agrupa por área na ordem fixa, soma totais e usa docstrings."""
    tests = parse_junit(JUNIT)
    report = build_report(
        tests,
        {"tests.test_dates::test_a": "Descrição A"},
        scenarios=[{"id": "x"}],
        duration=1.5,
        generated_at="2026-12-05T11:00:00.000Z",
    )
    assert report["totals"] == {"total": 4, "passed": 2, "failed": 1, "skipped": 1, "durationSeconds": 1.5}
    assert [g["area"] for g in report["groups"]] == ["Servidor e grafo", "Modelo real (e2e)", "Utilitários", "Outros"]
    util = next(g for g in report["groups"] if g["area"] == "Utilitários")
    assert util["tests"][0]["description"] == "Descrição A"
    assert util["tests"][0]["name"] == "test_a"
    assert report["scenarios"] == [{"id": "x"}]
    assert report["generatedAt"] == "2026-12-05T11:00:00.000Z"
