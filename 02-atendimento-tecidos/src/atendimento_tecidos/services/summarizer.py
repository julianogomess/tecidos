import logging

from langchain_core.messages import RemoveMessage

from atendimento_tecidos.prompts.v1.summarization import (
    SummarySchema,
    get_summarization_system_prompt,
    get_summarization_user_prompt,
)

logger = logging.getLogger(__name__)

SUMMARY_TRIGGER = 12
SUMMARY_KEEP = 4


class ConversationSummarizer:
    """Resume a parte antiga de conversas longas, fora do tempo de resposta à cliente."""

    def __init__(self, llm, store, trigger: int = SUMMARY_TRIGGER, keep: int = SUMMARY_KEEP) -> None:
        self._llm = llm
        self._store = store
        self._trigger = trigger
        self._keep = keep

    async def maybe_summarize(self, graph, thread_id: str, phone: str | None) -> bool:
        config = {"configurable": {"thread_id": thread_id}}
        try:
            values = (await graph.aget_state(config)).values
            messages = values.get("messages", [])
            if len(messages) <= self._trigger:
                return False
            old = messages[: -self._keep]
            history = [
                {"role": "cliente" if m.type == "human" else "atendente", "text": m.text}
                for m in old if m.type in ("human", "ai")
            ]
            previous = values.get("conversationSummary")
            result = await self._llm.generate_structured(
                get_summarization_system_prompt(),
                get_summarization_user_prompt(history, previous),
                SummarySchema,
            )
            if not result.success:
                logger.warning("⚠️  Conversation summarization failed: %s", result.error)
                return False
            summary = result.data.model_dump()
            await graph.aupdate_state(
                config,
                {"messages": [RemoveMessage(id=m.id) for m in old if m.id], "conversationSummary": summary},
                as_node="message",
            )
            if phone:
                await self._store.update_profile(phone, name=summary["customerName"], notes=summary["keyContext"])
            logger.info("🗜️  Conversation summarized (%d messages)", len(old))
            return True
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Error summarizing conversation: %s", exc)
            return False
