import logging

from langchain_core.messages import AIMessage

from atendimento_tecidos.graph.state import GraphState
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE
from atendimento_tecidos.prompts.v1.message_generator import (
    MessageSchema,
    get_system_prompt,
    get_user_prompt_template,
)

logger = logging.getLogger(__name__)

ACTION_INTENTS = ("human_support", "faq", "social_media", "product_recommendation")


def _scenario(state: GraphState) -> str:
    if state.get("error"):
        return "system_error"
    intent = state.get("intent")
    if intent not in ACTION_INTENTS:
        return "unknown"
    return f"{intent}_{'success' if state.get('actionSuccess') else 'error'}"


def create_message_generator_node(llm):
    async def message_generator(state: GraphState) -> dict:
        logger.info("💬 Generating response message...")
        try:
            details = {
                "customerName": state.get("customerName"),
                "actionData": state.get("actionData"),
                "actionError": state.get("actionError"),
            }
            if state.get("error"):
                details["systemError"] = True
            result = await llm.generate_structured(
                get_system_prompt(),
                get_user_prompt_template({"scenario": _scenario(state), "details": details}),
                MessageSchema,
            )
            if not result.success:
                logger.info("⚠️  Message generation failed: %s", result.error)
                return {"messages": [AIMessage("Desculpe, errei!")]}
            logger.info("✅ Message generated: %s", result.data.message)
            return {"messages": [AIMessage(result.data.message)]}
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Error in messageGenerator node: %s", exc)
            return {"messages": [AIMessage(GENERIC_ERROR_MESSAGE)]}

    return message_generator
