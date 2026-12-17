import pytest
from langchain_core.messages import HumanMessage

from atendimento_tecidos.graph.nodes.store_info import create_store_info_node
from atendimento_tecidos.portal.knowledge import ChunkIndex, KnowledgeIndex, chunk, query_terms
from atendimento_tecidos.portal.repository import PortalRepository
from atendimento_tecidos.services.openrouter_service import StructuredResult
from tests.fakes import FakeLLM

PARKING = {"id": "estacionamento", "title": "Estacionamento",
           "text": "Temos estacionamento conveniado na Rua Almirante Barroso, 410, com 1 hora grátis."}
CUT = {"id": "corte", "title": "Corte mínimo", "text": "Vendemos a partir de meio metro (50 cm) em qualquer tecido."}


@pytest.fixture
async def repo(tmp_path):
    r = await PortalRepository.open(tmp_path / "app.db")
    yield r
    await r.close()


def test_chunk_respects_size_and_keeps_text():
    text = "\n\n".join(f"Parágrafo {i}. " + "Frase curta. " * 20 for i in range(10))
    pieces = chunk(text, size=300)
    assert len(pieces) > 1 and all(len(p) <= 300 for p in pieces)
    assert "".join(pieces).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(" ", "")
    assert chunk("curto") == ["curto"]


def test_query_terms_drop_stopwords_and_stem():
    assert query_terms("Vocês têm onde estacionar?") == ['"estaci"*']
    assert query_terms("oi") == []


async def test_search_finds_by_keyword_and_variant_without_accents(repo):
    """'onde estacionar' acha a nota de estacionamento; 'meio metro' acha o corte mínimo."""
    llm = FakeLLM({ChunkIndex: StructuredResult(success=True, data=ChunkIndex(
        title="Estacionamento", summary="Onde parar o carro", keywords=["parar o carro", "vaga", "estacionar"]))})
    index = KnowledgeIndex(repo, llm)
    await index.sync([], [PARKING, CUT])
    found = await index.search("tem vaga pra parar o carro?")
    assert found[0]["title"] == "Estacionamento" and "conveniado" in found[0]["text"]
    assert (await index.search("onde ESTACIONÁR"))[0]["title"] == "Estacionamento"
    assert "50 cm" in (await index.search("vende meio metro?"))[0]["text"]


async def test_llm_failure_still_indexes_text(repo):
    index = KnowledgeIndex(repo, FakeLLM({ChunkIndex: StructuredResult(success=False, error="x")}))
    await index.index_note(CUT)
    assert (await index.search("corte minimo"))[0]["title"] == "Corte mínimo"


async def test_removing_or_changing_notes_updates_results(repo):
    index = KnowledgeIndex(repo)
    await index.sync([], [PARKING, CUT])
    await index.sync([PARKING, CUT], [CUT])
    assert await index.search("estacionamento") == []
    changed = {**CUT, "text": "Agora vendemos a partir de 1 metro."}
    await index.sync([CUT], [changed])
    assert "1 metro" in (await index.search("corte minimo"))[0]["text"]
    await index.rebuild([PARKING])
    assert await index.search("corte") == []
    assert not await index.is_empty()


async def test_store_info_adds_knowledge(repo):
    """A dúvida sobre a loja traz os trechos das notas que respondem a pergunta."""
    index = KnowledgeIndex(repo)
    await index.sync([], [PARKING])
    out = await create_store_info_node(index)(
        {"subject": "estacionamento", "messages": [HumanMessage("vcs tem estacionamento?")]}
    )
    assert out["actionData"]["conhecimento"][0]["titulo"] == "Estacionamento"


async def test_store_info_survives_index_failure():
    class Broken:
        async def search(self, question, k=3):
            raise RuntimeError("db fechado")

    out = await create_store_info_node(Broken())({"subject": "x", "messages": [HumanMessage("x")]})
    assert out["actionSuccess"] is True and "conhecimento" not in out["actionData"]
