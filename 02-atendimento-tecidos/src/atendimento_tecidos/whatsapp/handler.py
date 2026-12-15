import asyncio
import datetime as dt
import logging

from langchain_core.messages import HumanMessage

from atendimento_tecidos.config import Settings
from atendimento_tecidos.texts import (
    GENERIC_ERROR_MESSAGE,
    NON_TEXT_MESSAGE,
    RATE_LIMIT_MESSAGE,
    STAFF_HELP,
    TEMPLATE_NEW_TICKET,
    handoff_notice,
    staff_closed,
    staff_not_found,
)
from atendimento_tecidos.utils.profile import interest_from_turn
from atendimento_tecidos.whatsapp.formatting import mask_phone, to_whatsapp
from atendimento_tecidos.whatsapp.parsing import IncomingMessage
from atendimento_tecidos.whatsapp.staff import find_staff, parse_staff_command, template_param

HANDOFF_NOTICE_EVERY = dt.timedelta(minutes=30)

logger = logging.getLogger(__name__)


class MessageHandler:
    """Processa uma mensagem recebida: dedupe, limites, grafo e resposta no WhatsApp."""

    def __init__(self, graph, store, whatsapp, staff: list[dict], settings: Settings, summarizer=None) -> None:
        self._graph = graph
        self._store = store
        self._whatsapp = whatsapp
        self._staff = staff
        self._settings = settings
        self._summarizer = summarizer
        # trava por telefone + quantas mensagens a usam (rodando ou na fila); some quando chega a 0
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    async def _send(self, to: str, text: str, delivered: list[str] | None = None) -> None:
        for part in to_whatsapp(text):
            await self._whatsapp.send_text(to, part)
            if delivered is not None:
                delivered.append(part)

    async def handle(self, msg: IncomingMessage) -> None:
        who = mask_phone(msg.wa_id)
        if not await self._store.mark_message_seen(msg.id):
            logger.info("🔁 Duplicate message from %s ignored", who)
            return
        lock, users = self._locks.get(msg.wa_id, (asyncio.Lock(), 0))
        self._locks[msg.wa_id] = (lock, users + 1)
        try:
            async with lock:
                await self._process(msg, who)
        finally:
            lock, users = self._locks[msg.wa_id]
            if users <= 1:
                del self._locks[msg.wa_id]
            else:
                self._locks[msg.wa_id] = (lock, users - 1)

    async def _process(self, msg: IncomingMessage, who: str) -> None:
        logger.info("📩 Message from %s (%s)", who, msg.kind)
        delivered: list[str] = []
        try:
            if find_staff(msg.wa_id, self._staff) is not None:
                await self._staff_command(msg, who)
                return
            if await self._store.hit_rate_limit(msg.wa_id, self._settings.rate_limit_per_hour):
                logger.warning("🚦 Rate limit reached for %s", who)
                if await self._store.once_per(f"rate:{msg.wa_id}", minutes=60):
                    await self._send(msg.wa_id, RATE_LIMIT_MESSAGE, delivered)
                return
            if msg.kind != "text":
                await self._send(msg.wa_id, NON_TEXT_MESSAGE, delivered)
                return
            handoff = await self._store.active_handoff(msg.wa_id)
            if handoff is not None:
                await self._handoff_notice(msg.wa_id, handoff, who)
                return
            thread_id, result = await self._answer(msg, who)
            await self._send(msg.wa_id, result["messages"][-1].content, delivered)
            logger.info("📤 Reply sent to %s", who)
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Error handling message from %s: %s", who, exc)
            if delivered:
                return  # a cliente já recebeu (parte d)a resposta: não mandar erro por cima
            try:
                await self._whatsapp.send_text(msg.wa_id, GENERIC_ERROR_MESSAGE)
            except Exception as send_exc:  # noqa: BLE001
                logger.error("❌ Could not send error message to %s: %s", who, send_exc)
            return
        await self._after_reply(msg.wa_id, thread_id, result, who)

    async def _after_reply(self, phone: str, thread_id: str, result: dict, who: str) -> None:
        """Passos depois da resposta entregue: falhas aqui só vão para o log."""
        if result.get("intent") == "human_support" and result.get("actionSuccess"):
            try:
                await self._start_handoff(phone, result["actionData"], who)
            except Exception as exc:  # noqa: BLE001
                logger.error("❌ Could not start handoff for %s: %s", who, exc)
        await self._remember(phone, result, who)
        if self._summarizer is not None:
            await self._summarizer.maybe_summarize(self._graph, thread_id, phone)

    async def _staff_command(self, msg: IncomingMessage, who: str) -> None:
        command, protocol = parse_staff_command(msg.text if msg.kind == "text" else None)
        if command == "fim":
            closed = await self._store.end_handoff(protocol)
            logger.info("👩‍💼 Staff %s closed %s: %s", who, protocol, closed)
            await self._send(msg.wa_id, staff_closed(protocol) if closed else staff_not_found(protocol))
            return
        await self._send(msg.wa_id, STAFF_HELP)

    async def _handoff_notice(self, phone: str, handoff: dict, who: str) -> None:
        last = handoff["lastNoticeAt"]
        if last is not None and self._store.now() - last < HANDOFF_NOTICE_EVERY:
            logger.info("🤫 %s is with %s; notice already sent", who, handoff["protocol"])
            return
        await self._store.touch_handoff_notice(phone)
        await self._send(phone, handoff_notice(handoff["protocol"], handoff["attendant"]))

    async def _start_handoff(self, phone: str, ticket: dict, who: str) -> None:
        protocol = ticket["protocol"]
        await self._store.start_handoff(phone, protocol, ticket["attendant"], self._settings.handoff_hours)
        attendant_phone = ticket.get("attendantPhone")
        if not attendant_phone:
            logger.info("ℹ️  %s opened for %s; attendant has no phone, no notice sent", protocol, who)
            return
        params = [
            template_param(protocol),
            template_param(ticket.get("customerName", "")),
            template_param(ticket.get("subject", "")),
            f"https://wa.me/{phone}",
        ]
        try:
            await self._whatsapp.send_template(attendant_phone, TEMPLATE_NEW_TICKET, params)
            await self._store.set_ticket_notified(protocol, True)
            logger.info("🔔 Attendant notified about %s", protocol)
        except Exception as exc:  # noqa: BLE001
            await self._store.set_ticket_notified(protocol, False)
            logger.error("❌ Could not notify attendant about %s: %s", protocol, exc)

    async def _load_profile(self, phone: str, who: str) -> dict | None:
        try:
            return await self._store.get_profile(phone)
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Could not load profile of %s: %s", who, exc)
            return None

    async def _remember(self, phone: str, result: dict, who: str) -> None:
        """Guarda no perfil o nome e o interesse deste turno (sem chamar o modelo)."""
        try:
            await self._store.update_profile(
                phone, name=result.get("customerName"), interest=interest_from_turn(result)
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Could not update profile of %s: %s", who, exc)

    async def _answer(self, msg: IncomingMessage, who: str) -> tuple[str, dict]:
        thread_id = await self._store.session_thread(msg.wa_id, self._settings.session_timeout_hours)
        result = await self._graph.ainvoke(
            {
                "messages": [HumanMessage(msg.text)],
                "customerPhone": msg.wa_id,
                "profileName": msg.profile_name or "",
                "customerProfile": await self._load_profile(msg.wa_id, who),
            },
            {"configurable": {"thread_id": thread_id}},
        )
        return thread_id, result
