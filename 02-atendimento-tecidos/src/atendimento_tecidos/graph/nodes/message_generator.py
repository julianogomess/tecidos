import logging

from langchain_core.messages import AIMessage

from atendimento_tecidos.graph.state import GraphState
from atendimento_tecidos.prompts.v1.message_generator import (
    MessageSchema,
    get_system_prompt,
    get_user_prompt_template,
)

logger = logging.getLogger(__name__)


def create_message_generator_node(llm):
    async def message_generator(state: GraphState) -> dict:
        logger.info("💬 Generating response message...")
        try:
            outcome = "success" if state.get("actionSuccess") else "error"
            scenario = f"{state.get('intent') or 'unknown'}_{outcome}"
            details = {
                "professionalName": state.get("professionalName"),
                "datetime": state.get("datetime"),
                "patientName": state.get("patientName"),
                "error": state.get("error"),
            }
            result = await llm.generate_structured(
                get_system_prompt(),
                get_user_prompt_template({"scenario": scenario, "details": details}),
                MessageSchema,
            )
            if not result.success:
                logger.info("⚠️  Message generation failed: %s", result.error)
                return {"messages": [AIMessage("Desculpe, errei!")]}
            logger.info("✅ Message generated: %s", result.data.message)
            return {"messages": [AIMessage(result.data.message)]}
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Error in messageGenerator node: %s", exc)
            return {"messages": [AIMessage("An error occurred while processing your request.")]}

    return message_generator
