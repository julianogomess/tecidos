from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class GraphState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    # preenchidos pelo webhook do WhatsApp a cada mensagem
    customerPhone: str
    profileName: str
    # memória: perfil salvo da cliente (carregado a cada mensagem) e resumo da conversa longa
    customerProfile: dict
    conversationSummary: dict
    # produtos mostrados na última recomendação (sobrevive aos turnos, para 'quero o segundo')
    lastShownProducts: list[dict]
    intent: Literal["human_support", "faq", "store_question", "social_media", "product_recommendation", "unknown"]
    customerName: str
    subject: str
    faqTopic: str
    socialNetwork: str
    category: str
    fabricType: str
    color: str
    usage: str
    maxPrice: float
    # canal de venda (loja, shopee, mercado_livre, whatsapp) e unidade do preço (metro, quilo...)
    channel: str
    unit: str
    productId: int
    actionSuccess: bool
    actionError: str
    actionData: Any
    error: str
    # validador de prompt injection (só quando GUARDRAIL_ATIVO): True se a mensagem foi barrada
    guardrailBlocked: bool
