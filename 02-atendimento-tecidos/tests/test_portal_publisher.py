import pytest

from atendimento_tecidos.content import (
    DEFAULT_CONTENT_DIR,
    content_to_dict,
    content_version,
    get_content,
    load_content,
    reset_content,
)
from atendimento_tecidos.portal.drafts import apply_drafts, missing_fields
from atendimento_tecidos.portal.publisher import Publisher, empresa_notes
from atendimento_tecidos.portal.repository import PortalRepository


@pytest.fixture(autouse=True)
def _fresh_content():
    reset_content()
    yield
    reset_content()


@pytest.fixture
async def repo(tmp_path):
    r = await PortalRepository.open(tmp_path / "app.db")
    yield r
    await r.close()


@pytest.fixture
async def publisher(repo):
    p = Publisher(repo)
    await p.ensure_initial(load_content(DEFAULT_CONTENT_DIR))
    await p.load_current()
    return p


def _snapshot() -> dict:
    return content_to_dict(load_content(DEFAULT_CONTENT_DIR))


def _draft(id=1, **fields) -> dict:
    return {"id": id, "target_key": None, **fields}


STORE_ONLY = {
    "name": "Crepe Amanda", "category": "Crepe", "fabricType": "crepe", "colors": ["preto"], "usages": [],
    "offers": [{"channel": "loja", "price": 70.0, "unit": "quilo", "mode": "atacado"}],
}


# ---------- apply_drafts ----------

def test_new_items_get_generated_keys():
    """Itens novos ganham id: produto = maior + 1; pergunta e nota a partir do texto, sem repetir."""
    snap = _snapshot()
    drafts = [
        _draft(1, type="produto", action="novo", payload=STORE_ONLY),
        _draft(2, type="pergunta", action="novo", payload={"question": "Tem estacionamento?", "answer": "Sim."}),
        _draft(3, type="pergunta", action="novo", payload={"question": "Tem estacionamento?", "answer": "Sim!"}),
        _draft(4, type="nota", action="novo", payload={"title": "Corte mínimo", "text": "50 cm."}),
    ]
    result, conflicts, summary = apply_drafts(snap, drafts)
    assert conflicts == []
    assert result["catalogo"][-1]["id"] == 13
    assert [f["id"] for f in result["faq"][-2:]] == ["tem_estacionamento", "tem_estacionamento_2"]
    assert result["notas"][0]["id"] == "corte_minimo"
    assert summary == "1 produto novo, 2 perguntas novas, 1 nota nova"


def test_change_applies_only_the_changed_fields():
    """'Altera' troca só os campos de changes, mantendo o resto do item."""
    snap = _snapshot()
    before = snap["catalogo"][0]
    new_offers = before["offers"] + [{"channel": "loja", "price": 80.0, "unit": "quilo"}]
    draft = _draft(type="produto", action="altera", target_key="1",
                   payload={"changes": {"offers": new_offers}, "before": {"offers": before["offers"]}})
    result, conflicts, _ = apply_drafts(snap, [draft])
    assert conflicts == []
    assert result["catalogo"][0]["offers"][-1]["channel"] == "loja"
    assert result["catalogo"][0]["name"] == before["name"]


def test_change_based_on_stale_value_is_a_conflict():
    """Se o campo mudou depois que o rascunho foi feito, o rascunho não sobrescreve: vira conflito."""
    snap = _snapshot()
    draft = _draft(7, type="pergunta", action="altera", target_key="frete",
                   payload={"changes": {"answer": "Novo"}, "before": {"answer": "texto antigo"}})
    result, conflicts, _ = apply_drafts(snap, [draft])
    assert conflicts == [7]
    assert result["faq"] == snap["faq"]


def test_remove_and_store_data():
    """Remove tira o item; dado_loja altera só os campos da loja."""
    snap = _snapshot()
    drafts = [
        _draft(1, type="rede", action="remove", target_key="tiktok", payload={}),
        _draft(2, type="dado_loja", action="altera", target_key="loja",
               payload={"changes": {"horario": "todo dia"}, "before": {"horario": snap["loja"]["horario"]}}),
    ]
    result, conflicts, summary = apply_drafts(snap, drafts)
    assert conflicts == []
    assert "tiktok" not in [r["network"] for r in result["redes"]]
    assert result["loja"]["horario"] == "todo dia"
    assert summary == "1 rede removida, 1 dado da loja alterado"


def test_missing_fields_in_plain_words():
    """O que falta aparece em palavras do dia a dia; link só é exigido nos canais online."""
    product = {"name": "Linho", "category": "Linho", "fabricType": "linho",
               "offers": [{"channel": "shopee", "unit": "metro"}, {"channel": "loja", "price": 10, "unit": "quilo"}]}
    assert missing_fields("produto", product) == ["preço (oferta 1)", "link (oferta 1)"]
    assert missing_fields("produto", {**STORE_ONLY}) == []
    assert missing_fields("pergunta", {"question": "Oi?"}) == ["resposta"]


# ---------- Publisher ----------

async def test_initial_load_stores_version_one_and_empresa_as_pending_notes(repo):
    """A carga inicial grava a versão 1 e transforma empresa.json em notas pendentes (não publicadas)."""
    p = Publisher(repo)
    empresa = {"nome": "X", "resumo": "Loja do Brás.", "lojas": [{"nome": "Lebitex", "endereco": "Rua A, 1"}]}
    assert await p.ensure_initial(load_content(DEFAULT_CONTENT_DIR), empresa) is True
    assert await p.ensure_initial(load_content(DEFAULT_CONTENT_DIR), empresa) is False
    assert [v["id"] for v in await repo.list_versions()] == [1]
    pending = await repo.list_drafts(status="pendente")
    assert [d["title"] for d in pending] == ["Sobre a loja", "Lojas físicas"]
    assert "Rua A, 1" in pending[1]["payload"]["text"]
    assert (await repo.latest_version())["snapshot"]["notas"] == []


def test_empresa_notes_skip_internal_sections():
    """Seções internas (identidade visual, pendências, fontes) não viram notas."""
    notes = empresa_notes({"identidadeVisual": {"cor": "azul"}, "pendencias": ["x"], "segmento": "Tecidos"})
    assert notes == [{"title": "Segmento", "text": "Tecidos"}]


async def test_publish_puts_new_version_in_force(repo, publisher):
    """Publicar grava uma versão nova, troca o conteúdo em vigor e marca os rascunhos como publicados."""
    draft_id = await repo.add_draft(source_id=None, type="produto", action="novo", target_key=None, payload=STORE_ONLY)
    await repo.update_draft(draft_id, status="aprovado")
    result = await publisher.publish("Ana")
    assert result["version"] == 2 and result["conflicts"] == []
    assert content_version() == 2
    assert get_content().products[-1]["name"] == "Crepe Amanda"
    assert (await repo.get_draft(draft_id))["status"] == "publicado"
    assert (await repo.list_versions())[0]["publishedBy"] == "Ana"


async def test_publish_invalid_content_saves_nothing(repo, publisher):
    """Um rascunho que deixaria o conteúdo inválido não grava versão e devolve os erros."""
    bad = {**STORE_ONLY, "offers": []}
    draft_id = await repo.add_draft(source_id=None, type="produto", action="novo", target_key=None, payload=bad)
    await repo.update_draft(draft_id, status="aprovado")
    result = await publisher.publish("Ana")
    assert any("pelo menos uma oferta" in e for e in result["errors"])
    assert [v["id"] for v in await repo.list_versions()] == [1]
    assert (await repo.get_draft(draft_id))["status"] == "aprovado"
    assert content_version() == 1


async def test_publish_conflict_returns_draft_to_review(repo, publisher):
    """Rascunho em conflito volta para pendente marcado como conflito; os outros são publicados."""
    stale = await repo.add_draft(source_id=None, type="pergunta", action="altera", target_key="frete",
                                 payload={"changes": {"answer": "Novo"}, "before": {"answer": "velho"}})
    ok = await repo.add_draft(source_id=None, type="nota", action="novo", target_key=None,
                              payload={"title": "Corte", "text": "Mínimo de 50 cm."})
    for d in (stale, ok):
        await repo.update_draft(d, status="aprovado")
    result = await publisher.publish("Ana")
    assert result["conflicts"] == [stale] and result["version"] == 2
    draft = await repo.get_draft(stale)
    assert draft["status"] == "pendente" and draft["conflict"] is True
    assert get_content().notes[0]["title"] == "Corte"


async def test_publish_only_selected_ids(repo, publisher):
    """'Salvar e publicar' publica só aquele rascunho, mesmo com outros aprovados."""
    a = await repo.add_draft(source_id=None, type="nota", action="novo", target_key=None, payload={"title": "A", "text": "a"})
    b = await repo.add_draft(source_id=None, type="nota", action="novo", target_key=None, payload={"title": "B", "text": "b"})
    for d in (a, b):
        await repo.update_draft(d, status="aprovado")
    await publisher.publish("Ana", only_ids=[b])
    assert [n["title"] for n in get_content().notes] == ["B"]
    assert (await repo.get_draft(a))["status"] == "aprovado"


async def test_nothing_approved(publisher):
    assert (await publisher.publish("Ana"))["errors"]


async def test_restore_creates_a_new_version(repo, publisher):
    """Voltar para uma versão antiga cria uma versão nova com a foto antiga; o histórico fica."""
    d = await repo.add_draft(source_id=None, type="nota", action="novo", target_key=None, payload={"title": "A", "text": "a"})
    await repo.update_draft(d, status="aprovado")
    await publisher.publish("Ana")
    new_id = await publisher.restore(1, "Bia")
    assert new_id == 3
    assert get_content().notes == []
    assert [v["id"] for v in await repo.list_versions()] == [3, 2, 1]
    assert (await repo.list_versions())[0]["summary"] == "Voltou para a versão 1"


async def test_indexer_receives_note_changes(repo):
    """Depois de publicar, o índice recebe as notas antigas e as novas."""
    calls = []

    class Indexer:
        async def sync(self, old, new):
            calls.append(([n["title"] for n in old], [n["title"] for n in new]))

    p = Publisher(repo, Indexer())
    await p.ensure_initial(load_content(DEFAULT_CONTENT_DIR))
    await p.load_current()
    d = await repo.add_draft(source_id=None, type="nota", action="novo", target_key=None, payload={"title": "A", "text": "a"})
    await repo.update_draft(d, status="aprovado")
    await p.publish("Ana")
    assert calls == [([], ["A"])]
