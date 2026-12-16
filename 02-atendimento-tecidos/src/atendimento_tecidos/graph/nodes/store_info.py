import logging

from atendimento_tecidos.content import get_content
from atendimento_tecidos.graph.state import GraphState

logger = logging.getLogger(__name__)

_MARKETPLACE_NAMES = {"mercado_livre": "Mercado Livre", "shopee": "Shopee"}


def store_facts() -> dict:
    """Tudo o que o atendimento sabe da loja, para responder dúvidas fora dos tópicos do FAQ.

    Sem telefones nem links de WhatsApp: a conversa já acontece no WhatsApp.
    """
    content = get_content()
    marketplaces = sorted({p["marketplace"] for p in content.products})
    return {
        "loja": content.store["nome"],
        "horarioDeAtendimento": content.store["horario"],
        "ondeVendemos": [_MARKETPLACE_NAMES.get(m, m) for m in marketplaces],
        "categorias": sorted({p["category"] for p in content.products}),
        "redesSociais": [s["network"] for s in content.social if s["network"] != "whatsapp"],
        "faq": [{"question": f["question"], "answer": f["answer"]} for f in content.faq],
    }


def create_store_info_node():
    async def store_info(state: GraphState) -> dict:
        logger.info("🏬 Gathering store info for: %s", state.get("subject"))
        return {"actionSuccess": True, "actionData": store_facts()}

    return store_info
