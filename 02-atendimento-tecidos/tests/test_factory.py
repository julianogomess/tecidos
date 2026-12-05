from atendimento_tecidos.config import Config
from atendimento_tecidos.graph import factory

_CFG = Config(api_key="x", http_referer="", x_title="t", models=["m"])


def test_graph_calls_share_one_appointment_service(monkeypatch):
    seen = []
    monkeypatch.setattr(factory, "load_config", lambda: _CFG)
    monkeypatch.setattr(factory, "_shared_service", None)
    monkeypatch.setattr(
        factory, "build_appointment_graph", lambda llm, service: seen.append(service) or object()
    )
    factory.graph()
    factory.graph()
    assert len(seen) == 2
    assert seen[0] is seen[1]


def test_build_graph_uses_its_own_service(monkeypatch):
    seen = []
    monkeypatch.setattr(factory, "load_config", lambda: _CFG)
    monkeypatch.setattr(factory, "_shared_service", None)
    monkeypatch.setattr(
        factory, "build_appointment_graph", lambda llm, service: seen.append(service) or object()
    )
    factory.build_graph()
    factory.build_graph()
    assert seen[0] is not seen[1]
