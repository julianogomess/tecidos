import logging

from langchain_core.messages import AIMessage, RemoveMessage

from atendimento_tecidos.graph.state import GraphState
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE
from atendimento_tecidos.utils.history import MAX_STORED_MESSAGES, recent_history
from atendimento_tecidos.prompts.v1.message_generator import (
    MessageSchema,
    get_system_prompt,
    get_user_prompt_template,
)

logger = logging.getLogger(__name__)

ACTION_INTENTS = ("human_support", "faq", "store_question", "social_media", "product_recommendation")
# telefones nunca vão para o modelo (o cliente não deve receber o número do atendente);
# o link de WhatsApp da loja também não, porque a conversa já acontece no WhatsApp
_PRIVATE_FIELDS = ("attendantPhone", "customerPhone", "whatsapp")


def _public(action_data):
    if isinstance(action_data, dict):
        return {k: v for k, v in action_data.items() if k not in _PRIVATE_FIELDS}
    return action_data


def _scenario(state: GraphState) -> str:
    if state.get("error"):
        return "system_error"
    intent = state.get("intent")
    if intent not in ACTION_INTENTS:
        return "unknown"
    return f"{intent}_{'success' if state.get('actionSuccess') else 'error'}"


def _reply(state: GraphState, text: str) -> dict:
    """Acrescenta a resposta e remove o que passar das mensagens guardadas."""
    messages = state.get("messages", [])
    excess = len(messages) + 1 - MAX_STORED_MESSAGES
    removed = [RemoveMessage(id=m.id) for m in messages[:excess] if m.id] if excess > 0 else []
    return {"messages": [*removed, AIMessage(text)]}


def create_message_generator_node(llm):
    async def message_generator(state: GraphState) -> dict:
        logger.info("💬 Generating response message...")
        try:
            messages = state.get("messages", [])
            details = {
                "customerName": state.get("customerName"),
                "actionData": _public(state.get("actionData")),
                "actionError": state.get("actionError"),
            }
            if state.get("error"):
                details["systemError"] = True
            result = await llm.generate_structured(
                get_system_prompt(),
                get_user_prompt_template({
                    "scenario": _scenario(state),
                    "details": details,
                    "question": messages[-1].text if messages else None,
                    "history": recent_history(messages),
                    "conversationSummary": state.get("conversationSummary"),
                    "customerProfile": state.get("customerProfile"),
                }),
                MessageSchema,
            )
            if not result.success:
                logger.info("⚠️  Message generation failed: %s", result.error)
                return _reply(state, "Desculpe, errei!")
            logger.info("✅ Message generated (%d chars)", len(result.data.message))
            return _reply(state, result.data.message)
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Error in messageGenerator node: %s", exc)
            return _reply(state, GENERIC_ERROR_MESSAGE)

    return message_generator
