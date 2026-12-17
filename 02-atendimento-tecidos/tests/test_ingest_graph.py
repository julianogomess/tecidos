import asyncio

import pytest

from atendimento_tecidos.content import DEFAULT_CONTENT_DIR, content_to_dict, load_content
from atendimento_tecidos.ingest.graph import build_ingest_graph, split_parts
from atendimento_tecidos.ingest.match import merge_offers, to_draft
from atendimento_tecidos.ingest.schemas import (
    DraftItem,
    FaqDraft,
    IngestResult,
    NoteDraft,
    OfferDraft,
    ProductDraft,
    StoreDraft,
    Transcription,
)
from atendimento_tecidos.ingest.service import IngestService
from atendimento_tecidos.portal.publisher import Publisher
from atendimento_tecidos.portal.repository import PortalRepository
from atendimento_tecidos.services.openrouter_service import StructuredResult
from tests.fakes import FakeLLM


def _snapshot() -> dict:
    return content_to_dict(load_content(DEFAULT_CONTENT_DIR))


def _product_item(**product) -> DraftItem:
    return DraftItem(kind="produto", title=product.get("name") or "x", reason="tabela", produto=ProductDraft(**product))


# ---------- match ----------

def test_existing_product_by_url_becomes_change_with_before():
    """Produto que já existe (mesmo link) vira 'altera', com a oferta nova acrescentada e o valor de antes."""
    snap = _snapshot()
    first = snap["catalogo"][0]
    url = first["offers"][0]["url"]
    item = _product_item(name="Outro nome", offers=[
        OfferDraft(channel=first["offers"][0]["channel"], price=99.0, unit="metro", url=url),
        OfferDraft(channel="loja", price=89.0, unit="quilo"),
    ])
    draft = to_draft(snap, item)
    assert draft["action"] == "altera" and draft["target_key"] == str(first["id"])
    offers = draft["payload"]["changes"]["offers"]
    assert offers[0]["price"] == 99.0 and offers[0]["url"] == url
    assert offers[1] == {"channel": "loja", "price": 89.0, "unit": "quilo", "mode": "varejo"}
    assert draft["payload"]["before"]["offers"] == first["offers"]
    assert "name" not in draft["payload"]["changes"]
    assert draft["missing"] == []


def test_new_product_without_price_lists_what_is_missing():
    """Produto novo sem preço e sem canal: o rascunho mostra o que falta, sem inventar."""
    item = _product_item(name="Crepe Amanda", category="Crepe", fabricType="Crepe", offers=[OfferDraft(unit="quilo")])
    draft = to_draft(_snapshot(), item)
    assert draft["action"] == "novo"
    assert draft["payload"]["fabricType"] == "crepe"
    assert draft["missing"] == ["onde vende", "preço"]


def test_url_dropped_for_store_offer():
    item = _product_item(name="X", category="C", fabricType="x",
                         offers=[OfferDraft(channel="loja", price=10, unit="metro", url="https://shopee.com.br/x")])
    assert "url" not in to_draft(_snapshot(), item)["payload"]["offers"][0]


def test_same_product_same_offer_is_no_change():
    """Ler de novo o que já está publicado não gera rascunho."""
    snap = _snapshot()
    first = snap["catalogo"][0]
    o = first["offers"][0]
    item = _product_item(name=first["name"], offers=[OfferDraft(channel=o["channel"], price=o["price"], unit=o["unit"], url=o["url"])])
    assert to_draft(snap, item) is None


def test_merge_offers_replaces_same_channel_unit_mode():
    current = [{"channel": "loja", "price": 80.0, "unit": "quilo", "mode": "varejo"}]
    merged = merge_offers(current, [{"channel": "loja", "price": 89.0, "unit": "quilo", "mode": "varejo"},
                                    {"channel": "loja", "price": 79.0, "unit": "quilo", "mode": "atacado"}])
    assert [o["price"] for o in merged] == [89.0, 79.0]


def test_faq_note_and_store_data():
    snap = _snapshot()
    faq = snap["faq"][0]
    changed = to_draft(snap, DraftItem(kind="pergunta", title="t", reason="r",
                                       pergunta=FaqDraft(question=faq["question"], answer="Nova resposta")))
    assert changed["action"] == "altera" and changed["payload"]["changes"] == {"answer": "Nova resposta"}
    note = to_draft(snap, DraftItem(kind="nota", title="Estacionamento", reason="r",
                                    nota=NoteDraft(title="Estacionamento", text="Tem estacionamento conveniado.")))
    assert note["action"] == "novo" and note["missing"] == []
    store = to_draft(snap, DraftItem(kind="dado_loja", title="Horário", reason="r", loja=StoreDraft(horario="todo dia")))
    assert store["payload"] == {"changes": {"horario": "todo dia"}, "before": {"horario": snap["loja"]["horario"]}}
    same = to_draft(snap, DraftItem(kind="dado_loja", title="h", reason="r", loja=StoreDraft(horario=snap["loja"]["horario"])))
    assert same is None


def test_split_parts_respects_size():
    text = "\n".join(f"linha {i} " + "x" * 50 for i in range(500))
    parts = split_parts(text, size=1000)
    assert len(parts) > 1 and all(len(p) <= 1000 for p in parts)
    assert "".join(parts) == text
    assert all(len(p) <= 100 for p in split_parts("y" * 450, size=100))


# ---------- graph ----------

INGEST = IngestResult(items=[
    DraftItem(kind="nota", title="Corte mínimo", reason="segundo parágrafo",
              nota=NoteDraft(title="Corte mínimo", text="Cortamos a partir de 50 cm.")),
    DraftItem(kind="produto", title="Crepe Amanda", reason="tabela, linha 2",
              produto=ProductDraft(name="Crepe Amanda", category="Crepe", fabricType="crepe",
                                   offers=[OfferDraft(channel="loja", price=70.0, unit="quilo", mode="atacado")])),
])


async def test_graph_reads_images_then_drafts():
    """Imagens são transcritas antes; o texto transcrito vai para a organização."""
    text_llm = FakeLLM({IngestResult: StructuredResult(success=True, data=INGEST)})
    vision = FakeLLM({Transcription: StructuredResult(success=True, data=Transcription(text="Contexto: tabela\nCrepe | 70 | kg"))})
    graph = build_ingest_graph(text_llm, vision)
    out = await graph.ainvoke({"filename": "foto.jpg", "text": "", "images": [b"\xff\xd8jpeg"]})
    assert "Crepe | 70 | kg" in text_llm.calls[0][1]
    assert "<<<MATERIAL" in text_llm.calls[0][1]
    assert [d["type"] for d in out["drafts"]] == ["nota", "produto"]
    assert vision.images == [[b"\xff\xd8jpeg"]]


async def test_graph_failure_raises_friendly_error():
    from atendimento_tecidos.ingest.graph import IngestError

    graph = build_ingest_graph(FakeLLM({IngestResult: StructuredResult(success=False, error="429")}), None)
    with pytest.raises(IngestError, match="Não consegui organizar"):
        await graph.ainvoke({"filename": "t", "text": "algo", "images": []})


# ---------- service ----------

@pytest.fixture
async def repo(tmp_path):
    r = await PortalRepository.open(tmp_path / "app.db")
    p = Publisher(r)
    await p.ensure_initial(load_content(DEFAULT_CONTENT_DIR))
    await p.load_current()
    yield r
    await r.close()


async def test_service_processes_text_into_pending_drafts(repo, tmp_path):
    """Um texto enviado vira rascunhos pendentes ligados ao envio, e o envio fica 'pronta'."""
    graph = build_ingest_graph(FakeLLM({IngestResult: StructuredResult(success=True, data=INGEST)}), None)
    service = IngestService(repo, graph, tmp_path / "fontes")
    sent = await service.submit_text("Cortamos a partir de 50 cm. Crepe Amanda na loja: 70 o quilo no atacado.", "Ana")
    await service.process(sent["id"])
    source = await repo.get_source(sent["id"])
    assert source["status"] == "pronta" and source["author"] == "Ana"
    drafts = await repo.list_drafts(source_id=sent["id"])
    assert [(d["type"], d["status"]) for d in drafts] == [("nota", "pendente"), ("produto", "pendente")]
    assert drafts[1]["reason"] == "tabela, linha 2"


async def test_service_stores_file_and_flags_duplicates(repo, tmp_path):
    graph = build_ingest_graph(FakeLLM({IngestResult: StructuredResult(success=True, data=IngestResult())}), None)
    service = IngestService(repo, graph, tmp_path / "fontes")
    first = await service.submit_file("linho;89".encode(), "tabela.csv", "Ana")
    again = await service.submit_file("linho;89".encode(), "../../tabela.csv", "Bia")
    assert first["duplicate"] is None and again["duplicate"]["id"] == first["id"]
    source = await repo.get_source(again["id"])
    assert source["filename"] == "tabela.csv"
    assert (tmp_path / "fontes" / str(again["id"])).read_bytes() == "linho;89".encode()
    await service.process(first["id"])
    source = await repo.get_source(first["id"])
    assert source["status"] == "pronta" and "nada novo" in source["error"]


async def test_service_failure_is_reported_not_raised(repo, tmp_path):
    graph = build_ingest_graph(FakeLLM({IngestResult: StructuredResult(success=False, error="boom")}), None)
    service = IngestService(repo, graph, tmp_path / "fontes")
    sent = await service.submit_text("algo", "Ana")
    await service.process(sent["id"])
    source = await repo.get_source(sent["id"])
    assert source["status"] == "falhou" and "Não consegui organizar" in source["error"]


async def test_service_requeues_unfinished_sources_on_start(repo, tmp_path):
    """Envio parado no meio (o servidor reiniciou) volta para a fila e é processado."""
    graph = build_ingest_graph(FakeLLM({IngestResult: StructuredResult(success=True, data=INGEST)}), None)
    source_id = await repo.add_source("texto", "Ana", extracted_text="x", status="organizando")
    service = IngestService(repo, graph, tmp_path / "fontes")
    await service.start()
    try:
        await asyncio.wait_for(service.queue.join(), timeout=5)
    finally:
        await service.stop()
    assert (await repo.get_source(source_id))["status"] == "pronta"
