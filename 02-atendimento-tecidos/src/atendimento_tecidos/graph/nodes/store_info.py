import logging

from atendimento_tecidos.content import CHANNEL_NAMES, CHANNELS, get_content
from atendimento_tecidos.graph.state import GraphState

logger = logging.getLogger(__name__)

MAX_KNOWLEDGE = 3


def store_facts() -> dict:
    """Tudo o que o atendimento sabe da loja, para responder dúvidas fora dos tópicos do FAQ.

    Sem telefones nem links de WhatsApp: a conversa já acontece no WhatsApp.
    """
    content = get_content()
    channels = {o["channel"] for p in content.products for o in p["offers"]}
    return {
        "loja": content.store["nome"],
        "horarioDeAtendimento": content.store["horario"],
        "ondeVendemos": [CHANNEL_NAMES[c] for c in CHANNELS if c in channels],
        "categorias": sorted({p["category"] for p in content.products}),
        "redesSociais": [s["network"] for s in content.social if s["network"] != "whatsapp"],
        "faq": [{"question": f["question"], "answer": f["answer"]} for f in content.faq],
    }


def _question(state: GraphState) -> str:
    messages = state.get("messages") or []
    text = messages[-1].text if messages else ""
    return " ".join(part for part in (state.get("subject"), text) if part)


def create_store_info_node(knowledge=None):
    """Com `knowledge` (índice de notas do portal), acrescenta os trechos que respondem à dúvida."""

    async def store_info(state: GraphState) -> dict:
        logger.info("🏬 Gathering store info...")
        facts = store_facts()
        if knowledge is not None:
            try:
                found = await knowledge.search(_question(state), k=MAX_KNOWLEDGE)
                if found:
                    facts["conhecimento"] = [{"titulo": f["title"], "texto": f["text"]} for f in found]
            except Exception as exc:  # noqa: BLE001
                # sem o índice, responde só com os dados da loja
                logger.error("❌ Knowledge search failed: %s", exc)
        return {"actionSuccess": True, "actionData": facts}

    return store_info
