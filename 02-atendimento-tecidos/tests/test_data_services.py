import re

import pytest

from atendimento_tecidos.services.catalog_service import CatalogService, products
from atendimento_tecidos.services.faq_service import FaqService, faq_items, faq_topics
from atendimento_tecidos.services.social_media_service import SocialMediaService, social_links
from atendimento_tecidos.services.support_service import ATTENDANTS, SupportService, business_hours, support_whatsapp


def test_search_by_fabric_ignores_accents():
    """Busca ignora acentos: 'algodao' encontra 'Algodão'."""
    assert len(products()) == 12
    result = CatalogService().search(fabric_type="ALGODAO", limit=12)
    assert result
    assert all("algod" in (r["fabricType"] + r["name"]).lower() for r in result)
    assert CatalogService().search(fabric_type="algodão cru")


def test_search_by_color_ignores_case():
    """Busca por cor ignora maiúsculas e minúsculas."""
    result = CatalogService().search(color="AZUL", limit=12)
    assert len(result) >= 2
    assert all(any("azul" in c.lower() for c in r["colors"]) for r in result)


def test_search_combined_filters_sorted_by_price():
    """Filtros combinados retornam resultados ordenados por preço."""
    result = CatalogService().search(color="azul", channel="mercado_livre", limit=12)
    assert len(result) == 2
    prices = [r["minPrice"] for r in result]
    assert prices == sorted(prices)
    assert all(o["channel"] == "mercado_livre" for r in result for o in r["offers"])
    capped = CatalogService().search(max_price=30, limit=12)
    assert capped and all(o["price"] <= 30 for r in capped for o in r["offers"])
    assert CatalogService().search(usage="Vestidos")


def test_search_limit_3():
    """A busca devolve no máximo 3 produtos."""
    result = CatalogService().search()
    assert len(result) == 3
    assert result == sorted(result, key=lambda r: r["minPrice"])
    result[0]["name"] = "mutado"
    assert CatalogService().search()[0]["name"] != "mutado"


def test_search_no_match_raises():
    """Busca sem resultado levanta erro de não encontrado."""
    with pytest.raises(ValueError, match="Nenhum produto encontrado com esses critérios"):
        CatalogService().search(fabric_type="couro")


def test_search_non_positive_max_price_ignored():
    """Preço máximo zero ou negativo é ignorado."""
    svc = CatalogService()
    assert svc.search(max_price=0, limit=12) == svc.search(limit=12)
    assert svc.search(max_price=-5, limit=12) == svc.search(limit=12)


def test_faq_known_topic():
    """Tópico de FAQ conhecido devolve a resposta cadastrada."""
    ids = {f["id"] for f in faq_items()}
    assert ids == {"frete", "pagamento", "prazo_entrega", "trocas_devolucoes",
                   "venda_por_metro", "cuidados_lavagem"}
    assert set(faq_topics()) == ids
    item = FaqService().get_answer("frete")
    assert item["id"] == "frete" and item["answer"] and item["question"]


def test_faq_unknown_topic_raises():
    """Tópico de FAQ desconhecido levanta erro."""
    with pytest.raises(ValueError, match="Não encontrei uma resposta para essa dúvida"):
        FaqService().get_answer("xyz")


def test_social_all_and_single():
    """Redes sociais: lista todas ou filtra uma específica."""
    svc = SocialMediaService()
    assert {s["network"] for s in svc.get_links()} == {
        "instagram", "tiktok", "youtube", "pinterest", "whatsapp"}
    assert len(social_links()) == 5
    single = svc.get_links("Instagram")
    assert len(single) == 1 and single[0]["network"] == "instagram"


def test_social_unknown_raises():
    """Rede social desconhecida levanta erro."""
    with pytest.raises(ValueError, match="Rede social não encontrada"):
        SocialMediaService().get_links("orkut")


async def test_open_ticket_sequential_protocol_and_round_robin():
    """Tickets recebem protocolos sequenciais e atendentes em rodízio."""
    svc = SupportService()
    tickets = [await svc.open_ticket("Ana", "Pedido") for _ in range(len(ATTENDANTS) + 1)]
    assert tickets[0]["protocol"] == "AUR-000001"
    assert tickets[1]["protocol"] == "AUR-000002"
    assert re.fullmatch(r"AUR-\d{6}", tickets[-1]["protocol"])
    assert [t["attendant"] for t in tickets[:len(ATTENDANTS)]] == ATTENDANTS
    assert tickets[-1]["attendant"] == ATTENDANTS[0]
    assert tickets[0]["customerName"] == "Ana" and tickets[0]["subject"] == "Pedido"
    assert tickets[0]["businessHours"] == business_hours()
    assert tickets[0]["whatsapp"].startswith("https://wa.me/")
    assert tickets[0]["createdAt"].endswith("Z")
    assert (await SupportService().open_ticket("B", "C"))["protocol"] == "AUR-000001"


def test_search_fabric_type_matches_product_name():
    """O tipo de tecido também casa com o nome do produto."""
    names = [r["name"] for r in CatalogService().search(fabric_type="algodão", limit=12)]
    assert "Malha Algodão Mescla" in names
    assert "Algodão Cru Natural" in names


def test_search_channel_underscore_equals_space():
    """Canal com underscore equivale ao nome com espaço."""
    spaced = CatalogService().search(channel="mercado livre", limit=12)
    assert spaced and all(o["channel"] == "mercado_livre" for r in spaced for o in r["offers"])


def test_whatsapp_single_source():
    """O número de WhatsApp vem de uma única fonte de dados."""
    wa = next(s for s in social_links() if s["network"] == "whatsapp")
    assert wa["url"] == support_whatsapp()


def test_search_by_category_ignores_accents():
    """A busca filtra pela categoria do catálogo, sem diferenciar acentos."""
    category = products()[0]["category"]
    result = CatalogService().search(category=category.upper(), limit=12)
    assert result and all(r["category"] == category for r in result)
    with pytest.raises(ValueError):
        CatalogService().search(category="categoria que não existe")


# ---------- ofertas: o mesmo produto com preços diferentes por canal e unidade ----------

LINHO = {
    "id": 1, "name": "Linho Listrado", "category": "Linho", "fabricType": "linho", "colors": ["azul"],
    "usages": ["vestidos"],
    "offers": [
        {"channel": "loja", "price": 89.0, "unit": "quilo", "mode": "varejo"},
        {"channel": "loja", "price": 79.0, "unit": "quilo", "mode": "atacado", "minQuantity": "rolo fechado"},
        {"channel": "shopee", "price": 26.5, "unit": "metro", "url": "https://shopee.com.br/x"},
    ],
}
CREPE_LOJA = {
    "id": 2, "name": "Crepe Amanda", "category": "Crepe", "fabricType": "crepe",
    "offers": [{"channel": "loja", "price": 10.0, "unit": "quilo"}],
}


@pytest.fixture
def offers_catalog():
    from atendimento_tecidos.content import (
        content_from_dict, content_to_dict, get_content, reset_content, set_content,
    )

    snapshot = content_to_dict(get_content())
    snapshot["catalogo"] = [LINHO, CREPE_LOJA]
    content, errors = content_from_dict(snapshot)
    assert errors == []
    set_content(content, 99)
    yield
    reset_content()


def test_search_filters_offers_by_channel(offers_catalog):
    """Filtrar por canal mostra só as ofertas daquele canal."""
    result = CatalogService().search(fabric_type="linho", channel="loja")
    assert [o["price"] for o in result[0]["offers"]] == [79.0, 89.0]
    assert result[0]["minPrice"] == 79.0


def test_max_price_never_compares_different_units(offers_catalog):
    """'Até 20 o metro' não traz o crepe de R$ 10 o quilo; sem unidade, traz."""
    with pytest.raises(ValueError):
        CatalogService().search(max_price=20, unit="metro", limit=12)
    assert [p["name"] for p in CatalogService().search(max_price=30, unit="metro", limit=12)] == ["Linho Listrado"]
    assert [p["name"] for p in CatalogService().search(max_price=20, limit=12)] == ["Crepe Amanda"]


def test_store_only_product_is_found_and_sorted_by_min_price(offers_catalog):
    """Produto só da loja (sem link) aparece, ordenado pelo menor preço entre as ofertas."""
    result = CatalogService().search(limit=12)
    assert [p["name"] for p in result] == ["Crepe Amanda", "Linho Listrado"]
    assert "url" not in result[0]["offers"][0] or not result[0]["offers"][0].get("url")


def test_get_returns_all_offers(offers_catalog):
    """Pedir um produto pelo id traz todas as ofertas, da mais barata para a mais cara."""
    assert [o["price"] for o in CatalogService().get(1)["offers"]] == [26.5, 79.0, 89.0]
