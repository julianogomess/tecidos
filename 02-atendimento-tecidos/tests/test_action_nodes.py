import pytest

from atendimento_tecidos.graph.nodes.faq import create_faq_node
from atendimento_tecidos.graph.nodes.human_support import create_human_support_node
from atendimento_tecidos.graph.nodes.product_recommendation import (
    create_product_recommendation_node,
)
from atendimento_tecidos.graph.nodes.social_media import create_social_media_node
from atendimento_tecidos.services.catalog_service import CatalogService
from atendimento_tecidos.services.faq_service import FaqService
from atendimento_tecidos.services.social_media_service import SocialMediaService, social_links
from atendimento_tecidos.services.support_service import SupportService


async def test_human_support_success_returns_ticket():
    """Atendimento humano com nome informado abre um ticket com protocolo."""
    node = create_human_support_node(SupportService())
    out = await node({"customerName": "  Maria  ", "subject": " pedido atrasado "})
    assert out["actionSuccess"] is True
    assert out["actionData"]["protocol"].startswith("AUR-")
    assert out["actionData"]["customerName"] == "Maria"
    assert out["actionData"]["subject"] == "pedido atrasado"


async def test_human_support_missing_name():
    """Atendimento humano sem nome falha pedindo o nome ao cliente."""
    out = await create_human_support_node(SupportService())({"subject": "troca"})
    assert out["actionSuccess"] is False
    assert "Nome do cliente é obrigatório" in out["actionError"]


@pytest.mark.parametrize("blank", ["", "   "])
async def test_human_support_blank_name_is_missing(blank):
    """Nome em branco ou só com espaços conta como nome ausente."""
    out = await create_human_support_node(SupportService())(
        {"customerName": blank, "subject": "troca"}
    )
    assert out["actionSuccess"] is False
    assert "Nome do cliente é obrigatório" in out["actionError"]


async def test_human_support_missing_both_joined():
    """Quando faltam nome e motivo, o pedido de dados junta os dois campos."""
    out = await create_human_support_node(SupportService())({})
    assert out["actionError"] == "Nome do cliente é obrigatório, Assunto é obrigatório"


async def test_faq_success_returns_item():
    """FAQ com tópico conhecido devolve o item correspondente."""
    out = await create_faq_node(FaqService())({"faqTopic": "frete"})
    assert out["actionSuccess"] is True
    assert out["actionData"]["id"] == "frete"
    assert "answer" in out["actionData"]


async def test_faq_unknown_topic():
    """FAQ com tópico desconhecido falha e lista os tópicos disponíveis."""
    out = await create_faq_node(FaqService())({"faqTopic": "garantia"})
    assert out == {
        "actionSuccess": False,
        "actionError": "Não encontrei uma resposta para essa dúvida",
    }


async def test_faq_missing_topic():
    """FAQ sem tópico falha pedindo o assunto da dúvida."""
    out = await create_faq_node(FaqService())({"faqTopic": "  "})
    assert out["actionSuccess"] is False
    assert "Tema da dúvida é obrigatório" in out["actionError"]


async def test_social_all_networks_when_blank():
    """Redes sociais sem rede informada devolve todas as redes."""
    out = await create_social_media_node(SocialMediaService())({"socialNetwork": "  "})
    assert out["actionSuccess"] is True
    assert len(out["actionData"]) == len(social_links())


async def test_social_single_network():
    """Redes sociais com uma rede informada devolve só essa rede."""
    out = await create_social_media_node(SocialMediaService())({"socialNetwork": "instagram"})
    assert out["actionSuccess"] is True
    assert [n["network"] for n in out["actionData"]] == ["instagram"]


async def test_social_unknown_network_lists_available():
    """Rede social desconhecida falha e lista as redes disponíveis."""
    out = await create_social_media_node(SocialMediaService())({"socialNetwork": "facebook"})
    assert out["actionSuccess"] is False
    assert out["actionError"] == "Rede social não encontrada"
    assert out["actionData"] == {
        "availableNetworks": ["instagram", "tiktok", "youtube", "pinterest", "whatsapp"]
    }


async def test_product_success():
    """Recomendação de produtos com filtros válidos devolve os tecidos encontrados."""
    out = await create_product_recommendation_node(CatalogService())(
        {"color": "azul", "channel": "mercado_livre"}
    )
    assert out["actionSuccess"] is True
    assert out["actionData"]
    assert all("azul" in [c.lower() for c in p["colors"]] for p in out["actionData"])


async def test_product_no_match_message():
    """Recomendação sem nenhum tecido compatível devolve mensagem de nada encontrado."""
    out = await create_product_recommendation_node(CatalogService())(
        {"fabricType": "seda", "color": "azul", "maxPrice": 1}
    )
    assert out == {
        "actionSuccess": False,
        "actionError": "Nenhum produto encontrado com esses critérios",
    }


async def test_product_blank_filters_ignored():
    """Filtros de produto em branco são ignorados na busca."""
    node = create_product_recommendation_node(CatalogService())
    blank = await node(
        {"fabricType": "", "color": "  ", "usage": "", "channel": "", "unit": "", "maxPrice": 0}
    )
    none = await node({})
    assert blank["actionSuccess"] is True
    assert blank["actionData"] == none["actionData"]


async def test_product_unexpected_exception_is_generic():
    """Exceção inesperada na busca de produtos vira mensagem genérica, sem vazar detalhes."""
    class Boom:
        def search(self, **kwargs):
            raise RuntimeError("segredo interno")

    out = await create_product_recommendation_node(Boom())({})
    assert out["actionSuccess"] is False
    assert out["actionError"] == "Não foi possível concluir a solicitação"


async def test_product_success_records_shown_products():
    """A recomendação guarda os produtos mostrados (id, nome, preço) para o próximo turno."""
    out = await create_product_recommendation_node(CatalogService())({"fabricType": "linho"})
    assert [p["id"] for p in out["lastShownProducts"]] == [p["id"] for p in out["actionData"]]
    assert set(out["lastShownProducts"][0]) == {"id", "name", "fabricType", "colors", "offers"}
    assert set(out["lastShownProducts"][0]["offers"][0]) == {"channel", "price", "unit", "mode"}


async def test_product_selected_by_id():
    """Com productId, o nó devolve só aquele produto, ignorando os filtros."""
    out = await create_product_recommendation_node(CatalogService())({"productId": 2, "color": "Azul"})
    assert out["actionSuccess"] is True
    assert [p["id"] for p in out["actionData"]] == [2]
    assert out["lastShownProducts"][0]["id"] == 2


async def test_product_unknown_id():
    """productId inexistente vira erro amigável e não apaga os produtos mostrados."""
    out = await create_product_recommendation_node(CatalogService())({"productId": 999})
    assert out == {"actionSuccess": False, "actionError": "Produto não encontrado no catálogo"}


async def test_store_question_returns_store_facts_without_phones():
    """Dúvida sobre a loja recebe horário, canais de venda e o FAQ inteiro, sem telefone nem link de WhatsApp."""
    from atendimento_tecidos.content import get_content
    from atendimento_tecidos.graph.nodes.store_info import create_store_info_node

    out = await create_store_info_node()({"subject": "horário de sábado"})
    data = out["actionData"]
    content = get_content()
    assert out["actionSuccess"] is True
    assert data["horarioDeAtendimento"] == content.store["horario"]
    assert data["ondeVendemos"] == ["Shopee", "Mercado Livre"]
    assert len(data["faq"]) == len(content.faq)
    raw = str(data)
    assert content.store["whatsappExibicao"] not in raw
    assert content.store["whatsappLink"] not in raw
