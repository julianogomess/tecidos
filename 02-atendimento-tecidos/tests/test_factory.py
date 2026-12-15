from atendimento_tecidos.config import Config
from atendimento_tecidos.graph import factory

_CFG = Config(api_key="x", http_referer="", x_title="t", models=["m"])


def _spy(monkeypatch):
    seen = []
    monkeypatch.setattr(factory, "load_config", lambda: _CFG)
    monkeypatch.setattr(factory, "_shared_services", None)
    monkeypatch.setattr(
        factory,
        "build_conversation_graph",
        lambda llm, *services, **kwargs: seen.append(services) or object(),
    )
    return seen


def test_graph_calls_share_the_same_services(monkeypatch):
    """Chamadas ao mesmo grafo compartilham as mesmas instâncias de serviços."""
    seen = _spy(monkeypatch)
    factory.graph()
    factory.graph()
    assert len(seen) == 2
    assert len(seen[0]) == 4
    assert all(a is b for a, b in zip(seen[0], seen[1]))


def test_build_graph_creates_fresh_services_each_call(monkeypatch):
    """Cada build_graph cria serviços novos, sem estado compartilhado."""
    seen = _spy(monkeypatch)
    factory.build_graph()
    factory.build_graph()
    assert all(a is not b for a, b in zip(seen[0], seen[1]))
