import re

import pytest

from atendimento_tecidos.services.catalog_service import PRODUCTS, CatalogService
from atendimento_tecidos.services.faq_service import FAQ, FAQ_TOPICS, FaqService
from atendimento_tecidos.services.social_media_service import (
    SOCIAL_MEDIA,
    SocialMediaService,
)
from atendimento_tecidos.services.support_service import (
    ATTENDANTS,
    BUSINESS_HOURS,
    SupportService,
)


def test_search_by_fabric_ignores_accents():
    """Busca ignora acentos: 'algodao' encontra 'Algodão'."""
    assert len(PRODUCTS) == 12
    result = CatalogService().search(fabric_type="ALGODAO", limit=12)
    assert result
    assert all("algod" in (r["fabricType"] + r["name"]).lower() for r in result)
    assert CatalogService().search(fabric_type="algodão cru")


def test_search_by_color_ignores_case():
    """Busca por cor ignora maiúsculas e minúsculas."""
    result = CatalogService().search(color="AZUL", limit=12)
    assert len(result) >= 2
    assert all("azul" in r["color"].lower() for r in result)


def test_search_combined_filters_sorted_by_price():
    """Filtros combinados retornam resultados ordenados por preço."""
    result = CatalogService().search(color="azul", marketplace="mercado_livre", limit=12)
    assert len(result) == 2
    prices = [r["price"] for r in result]
    assert prices == sorted(prices)
    assert all(r["marketplace"] == "mercado_livre" for r in result)
    capped = CatalogService().search(max_price=30, limit=12)
    assert capped and all(r["price"] <= 30 for r in capped)
    assert CatalogService().search(usage="Vestidos")


def test_search_limit_3():
    """A busca devolve no máximo 3 produtos."""
    result = CatalogService().search()
    assert len(result) == 3
    assert result == sorted(result, key=lambda r: r["price"])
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
    ids = {f["id"] for f in FAQ}
    assert ids == {"frete", "pagamento", "prazo_entrega", "trocas_devolucoes",
                   "venda_por_metro", "cuidados_lavagem"}
    assert set(FAQ_TOPICS) == ids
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
    assert len(SOCIAL_MEDIA) == 5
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
    assert tickets[0]["businessHours"] == BUSINESS_HOURS
    assert tickets[0]["whatsapp"].startswith("https://wa.me/")
    assert tickets[0]["createdAt"].endswith("Z")
    assert (await SupportService().open_ticket("B", "C"))["protocol"] == "AUR-000001"


def test_search_fabric_type_matches_product_name():
    """O tipo de tecido também casa com o nome do produto."""
    names = [r["name"] for r in CatalogService().search(fabric_type="algodão", limit=12)]
    assert "Malha Algodão Mescla" in names
    assert "Algodão Cru Natural" in names


def test_search_marketplace_underscore_equals_space():
    """Marketplace com underscore equivale ao nome com espaço."""
    spaced = CatalogService().search(marketplace="mercado livre", limit=12)
    assert spaced and all(r["marketplace"] == "mercado_livre" for r in spaced)


def test_whatsapp_single_source():
    """O número de WhatsApp vem de uma única fonte de dados."""
    from atendimento_tecidos.services.support_service import SUPPORT_WHATSAPP

    wa = next(s for s in SOCIAL_MEDIA if s["network"] == "whatsapp")
    assert wa["url"] == SUPPORT_WHATSAPP


def test_search_by_category_ignores_accents():
    """A busca filtra pela categoria do catálogo, sem diferenciar acentos."""
    category = PRODUCTS[0]["category"]
    result = CatalogService().search(category=category.upper(), limit=12)
    assert result and all(r["category"] == category for r in result)
    with pytest.raises(ValueError):
        CatalogService().search(category="categoria que não existe")
