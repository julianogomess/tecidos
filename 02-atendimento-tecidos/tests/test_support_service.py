import json

import pytest

from atendimento_tecidos.config import DEFAULT_STAFF, load_staff
from atendimento_tecidos.graph.nodes.human_support import create_human_support_node
from atendimento_tecidos.services.support_service import SupportService
from atendimento_tecidos.storage import Store

TEAM = [
    {"nome": "Mariana Souza", "telefone": "5511988887777"},
    {"nome": "Carlos Lima", "telefone": "5511977776666"},
]


async def test_ticket_uses_profile_name_when_name_missing():
    """Sem nome na mensagem, o chamado usa o nome do perfil do WhatsApp."""
    node = create_human_support_node(SupportService(staff=TEAM))
    out = await node({"subject": "pedido atrasado", "profileName": " Ana Paula ", "customerPhone": "5511900001111"})
    assert out["actionSuccess"] is True
    assert out["actionData"]["customerName"] == "Ana Paula"
    assert out["actionData"]["customerPhone"] == "5511900001111"


async def test_ticket_still_requires_subject():
    """Mesmo com o nome do perfil, o assunto continua obrigatório."""
    node = create_human_support_node(SupportService(staff=TEAM))
    out = await node({"profileName": "Ana"})
    assert out["actionSuccess"] is False
    assert out["actionError"] == "Assunto é obrigatório"


async def test_ticket_carries_attendant_phone():
    """O chamado traz o telefone do atendente escolhido."""
    t = await SupportService(staff=TEAM).open_ticket("Ana", "Pedido")
    assert t["attendant"] == "Mariana Souza"
    assert t["attendantPhone"] == "5511988887777"
    assert t["customerPhone"] is None


async def test_ticket_persisted_with_store(tmp_path):
    """Com banco, protocolo e rodízio seguem o banco e o chamado fica gravado."""
    store = await Store.open(tmp_path / "app.db")
    try:
        svc = SupportService(store=store, staff=TEAM)
        first = await svc.open_ticket("Ana", "Pedido", "5511900001111")
        second = await SupportService(store=store, staff=TEAM).open_ticket("Bia", "Troca")
        assert (first["protocol"], first["attendant"]) == ("AUR-000001", "Mariana Souza")
        assert (second["protocol"], second["attendantPhone"]) == ("AUR-000002", "5511977776666")
        saved = await store.get_ticket("AUR-000001")
        assert saved["customerPhone"] == "5511900001111"
    finally:
        await store.close()


def test_load_staff_from_env(monkeypatch):
    """EQUIPE_JSON define nomes e telefones da equipe."""
    monkeypatch.setenv("EQUIPE_JSON", json.dumps(TEAM))
    assert load_staff() == TEAM


@pytest.mark.parametrize("phone", ["11988887777", "+5511988887777", "55 11 98888-7777", "551198888"])
def test_load_staff_rejects_bad_phone(monkeypatch, phone):
    """Telefone fora do formato 55+DDD+número impede a inicialização com mensagem clara."""
    monkeypatch.setenv("EQUIPE_JSON", json.dumps([{"nome": "Mariana", "telefone": phone}]))
    with pytest.raises(ValueError, match="EQUIPE_JSON.*Mariana.*55"):
        load_staff()


@pytest.mark.parametrize("raw", ["{ruim", "[]", '[{"telefone": "5511988887777"}]'])
def test_load_staff_rejects_bad_json(monkeypatch, raw):
    """JSON inválido, lista vazia ou item sem nome são rejeitados."""
    monkeypatch.setenv("EQUIPE_JSON", raw)
    with pytest.raises(ValueError, match="EQUIPE_JSON"):
        load_staff()


def test_load_staff_default_when_env_missing(monkeypatch):
    """Sem EQUIPE_JSON, usa a equipe fictícia, sem telefones."""
    monkeypatch.delenv("EQUIPE_JSON", raising=False)
    staff = load_staff()
    assert staff == DEFAULT_STAFF
    assert all(member["telefone"] is None for member in staff)
