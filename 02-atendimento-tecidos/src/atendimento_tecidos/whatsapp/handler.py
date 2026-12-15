import asyncio
import logging

from langchain_core.messages import HumanMessage

from atendimento_tecidos.config import Settings
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE, NON_TEXT_MESSAGE, RATE_LIMIT_MESSAGE
from atendimento_tecidos.whatsapp.formatting import mask_phone, to_whatsapp
from atendimento_tecidos.whatsapp.parsing import IncomingMessage

logger = logging.getLogger(__name__)


class MessageHandler:
    """Processa uma mensagem recebida: dedupe, limites, grafo e resposta no WhatsApp."""

    def __init__(self, graph, store, whatsapp, staff: list[dict], settings: Settings) -> None:
        self._graph = graph
        self._store = store
        self._whatsapp = whatsapp
        self._staff = staff
        self._settings = settings
        self._locks: dict[str, asyncio.Lock] = {}

    async def _send(self, to: str, text: str) -> None:
        for part in to_whatsapp(text):
            await self._whatsapp.send_text(to, part)

    async def handle(self, msg: IncomingMessage) -> None:
        who = mask_phone(msg.wa_id)
        if not await self._store.mark_message_seen(msg.id):
            logger.info("🔁 Duplicate message from %s ignored", who)
            return
        lock = self._locks.setdefault(msg.wa_id, asyncio.Lock())
        try:
            async with lock:
                await self._process(msg, who)
        finally:
            if not lock.locked() and self._locks.get(msg.wa_id) is lock:
                del self._locks[msg.wa_id]

    async def _process(self, msg: IncomingMessage, who: str) -> None:
        logger.info("📩 Message from %s (%s)", who, msg.kind)
        try:
            if await self._store.hit_rate_limit(msg.wa_id, self._settings.rate_limit_per_hour):
                logger.warning("🚦 Rate limit reached for %s", who)
                if await self._store.once_per(f"rate:{msg.wa_id}", minutes=60):
                    await self._send(msg.wa_id, RATE_LIMIT_MESSAGE)
                return
            if msg.kind != "text":
                await self._send(msg.wa_id, NON_TEXT_MESSAGE)
                return
            await self._send(msg.wa_id, await self._answer(msg))
            logger.info("📤 Reply sent to %s", who)
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Error handling message from %s: %s", who, exc)
            try:
                await self._whatsapp.send_text(msg.wa_id, GENERIC_ERROR_MESSAGE)
            except Exception as send_exc:  # noqa: BLE001
                logger.error("❌ Could not send error message to %s: %s", who, send_exc)

    async def _answer(self, msg: IncomingMessage) -> str:
        thread_id = await self._store.session_thread(msg.wa_id, self._settings.session_timeout_hours)
        result = await self._graph.ainvoke(
            {
                "messages": [HumanMessage(msg.text)],
                "customerPhone": msg.wa_id,
                "profileName": msg.profile_name or "",
            },
            {"configurable": {"thread_id": thread_id}},
        )
        return result["messages"][-1].content
