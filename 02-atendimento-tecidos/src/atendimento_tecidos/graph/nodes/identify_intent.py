import logging

from atendimento_tecidos.graph.state import GraphState
from atendimento_tecidos.texts import AI_UNAVAILABLE_MESSAGE
from atendimento_tecidos.utils.history import recent_history
from atendimento_tecidos.prompts.v1.identify_intent import (
    IntentSchema,
    get_system_prompt,
    get_user_prompt_template,
)

logger = logging.getLogger(__name__)

# Campos que valem só para o turno atual: zerados a cada mensagem nova.
TURN_FIELDS: tuple[str, ...] = (
    "intent", "customerName", "subject", "faqTopic", "socialNetwork", "category", "fabricType", "color",
    "usage", "maxPrice", "channel", "unit", "productId", "actionSuccess", "actionError", "actionData", "error",
)


# O que o classificador decidiu no turno anterior; vai ao prompt como previousTurn.
PREVIOUS_TURN_FIELDS: tuple[str, ...] = (
    "intent", "subject", "faqTopic", "socialNetwork", "category", "fabricType", "color",
    "usage", "maxPrice", "channel", "unit", "productId",
)


def previous_turn(state: GraphState) -> dict | None:
    """Campos extraídos no turno anterior (o state ainda os guarda até o reset deste turno)."""
    previous = {f: state[f] for f in PREVIOUS_TURN_FIELDS if state.get(f) is not None}
    return previous or None


def reset_turn(**values) -> dict:
    return {**{field: None for field in TURN_FIELDS}, **values}


def create_identify_intent_node(llm):
    async def identify_intent(state: GraphState) -> dict:
        logger.info("🔍 Identifying intent...")
        try:
            messages = state["messages"]
            question = messages[-1].text
            result = await llm.generate_structured(
                get_system_prompt(),
                get_user_prompt_template(
                    question,
                    recent_history(messages),
                    state.get("customerProfile"),
                    state.get("conversationSummary"),
                    previous_turn(state),
                    state.get("lastShownProducts"),
                ),
                IntentSchema,
            )
            if not result.success:
                logger.warning("⚠️  Intent identification failed: %s", result.error)
                return reset_turn(intent="unknown", error=AI_UNAVAILABLE_MESSAGE)
            intent_data = result.data.model_dump(exclude_none=True)
            # o raciocínio só serve para o modelo decidir melhor e para o log; não vai ao estado
            reasoning = intent_data.pop("reasoning", None)
            logger.info("✅ Intent identified: %s (%s)", intent_data.get("intent"), reasoning)
            return reset_turn(**intent_data)
        except Exception as exc:  # noqa: BLE001
            logger.exception("❌ Error in identifyIntent node: %s", exc)
            return reset_turn(intent="unknown", error=AI_UNAVAILABLE_MESSAGE)

    return identify_intent
