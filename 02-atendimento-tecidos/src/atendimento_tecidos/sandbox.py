"""Página de testes (/teste): conversar com o bot pelo mesmo fluxo do WhatsApp, sem enviar nada.

Cada chat é uma cliente de teste com um telefone fictício (55000…). As mensagens passam pelo
MessageHandler de produção (sessão, perfil, resumo, chamado e handoff); o que seria enviado pelo
WhatsApp é coletado e devolvido à página, inclusive o aviso ao atendente.
"""

import contextvars
import hashlib
import hmac
import html
import logging
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StringConstraints

from atendimento_tecidos.config import Settings
from atendimento_tecidos.whatsapp.handler import MessageHandler
from atendimento_tecidos.whatsapp.parsing import IncomingMessage
from atendimento_tecidos.whatsapp.staff import find_staff

logger = logging.getLogger(__name__)

PAGE_PATH = Path(__file__).resolve().parent / "static" / "teste.html"
COOKIE = "teste_sessao"
COOKIE_MAX_AGE = 30 * 24 * 60 * 60
MAX_FAILURES = 10
FAILURE_WINDOW_SECONDS = 15 * 60

_events: contextvars.ContextVar[list | None] = contextvars.ContextVar("sandbox_events", default=None)

ChatId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{6,64}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


def chat_phone(chat_id: str) -> str:
    """Telefone fictício e estável do chat (55000 + 8 dígitos): nunca é um número real."""
    digest = int(hashlib.sha256(chat_id.encode()).hexdigest(), 16)
    return f"55000{digest % 10**8:08d}"


class CollectingWhatsApp:
    """Faz o papel do WhatsAppClient: guarda o que seria enviado no lugar de enviar."""

    async def send_text(self, to: str, body: str) -> None:
        _collect({"to": to, "text": body})

    async def send_template(self, to: str, name: str, params: list[str]) -> None:
        _collect({"to": to, "template": name, "params": params})

    async def aclose(self) -> None:
        return None


def _collect(item: dict) -> None:
    events = _events.get()
    if events is not None:
        events.append(item)


@dataclass
class Sandbox:
    handler: MessageHandler
    store: object
    staff: list[dict]

    @classmethod
    def build(cls, graph, store, staff: list[dict], settings: Settings, summarizer=None) -> "Sandbox":
        handler = MessageHandler(graph, store, CollectingWhatsApp(), staff, settings, summarizer)
        return cls(handler=handler, store=store, staff=staff)

    async def send(self, chat_id: str, text: str, name: str | None) -> dict:
        phone = chat_phone(chat_id)
        msg = IncomingMessage(id=f"teste-{uuid.uuid4()}", wa_id=phone, profile_name=name, kind="text", text=text)
        return await self._run(msg, phone)

    async def end_handoff(self, chat_id: str) -> dict | None:
        """Simula o atendente mandando `#fim <protocolo>`; None se não há atendimento humano aberto."""
        phone = chat_phone(chat_id)
        handoff = await self.store.active_handoff(phone)
        if handoff is None:
            return None
        attendant = next((s for s in self.staff if s["nome"] == handoff["attendant"]), None)
        if attendant is None or not attendant.get("telefone"):
            # atendente sem telefone: não há quem mande o #fim; encerra direto
            await self.store.end_handoff(handoff["protocol"])
            return {"events": [], "handoff": None}
        msg = IncomingMessage(
            id=f"teste-{uuid.uuid4()}", wa_id=attendant["telefone"], profile_name=attendant["nome"],
            kind="text", text=f"#fim {handoff['protocol']}",
        )
        return await self._run(msg, phone)

    async def _run(self, msg: IncomingMessage, phone: str) -> dict:
        events: list[dict] = []
        token = _events.set(events)
        try:
            await self.handler.handle(msg)
        finally:
            _events.reset(token)
        handoff = await self.store.active_handoff(phone)
        return {
            "events": [self._describe(e, phone) for e in events],
            "handoff": {"protocol": handoff["protocol"], "attendant": handoff["attendant"]} if handoff else None,
        }

    def _describe(self, event: dict, phone: str) -> dict:
        if event["to"] == phone and "text" in event:
            return {"type": "reply", "text": event["text"]}
        member = find_staff(event["to"], self.staff)
        attendant = member["nome"] if member else "equipe"
        if "template" in event:
            protocol, customer, subject = (event["params"] + ["", "", ""])[:3]
            return {
                "type": "notice", "attendant": attendant, "protocol": protocol,
                "customerName": customer, "subject": subject,
            }
        return {"type": "staff", "attendant": attendant, "text": event["text"]}


class LoginRequest(BaseModel):
    senha: str


class MessageRequest(BaseModel):
    chatId: ChatId
    texto: Text
    nome: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None


class ChatRequest(BaseModel):
    chatId: ChatId


class FeedbackRequest(BaseModel):
    chatId: ChatId
    pergunta: Annotated[str, StringConstraints(max_length=4000)]
    resposta: Annotated[str, StringConstraints(max_length=8000)]
    avaliacao: Literal["ok", "problema"]
    comentario: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


def _session_token(password: str) -> str:
    return hmac.new(password.encode(), b"tecidos-aurora-teste-v1", hashlib.sha256).hexdigest()


def create_sandbox_router(password: str) -> APIRouter:
    router = APIRouter()
    token = _session_token(password)
    failures: list[float] = []

    def require_login(request: Request) -> None:
        if not hmac.compare_digest(request.cookies.get(COOKIE, ""), token):
            raise HTTPException(status_code=401, detail="Entre com a senha de testes.")

    def sandbox(request: Request) -> Sandbox:
        box = getattr(request.app.state, "sandbox", None)
        if box is None:
            raise HTTPException(status_code=503, detail="Página de testes ainda iniciando.")
        return box

    @router.get("/teste")
    async def page():
        from atendimento_tecidos.content import get_content

        name = html.escape(get_content().store["nome"])
        return HTMLResponse(PAGE_PATH.read_text(encoding="utf-8").replace("{{NOME}}", name))

    @router.post("/teste/api/entrar", status_code=204)
    async def login(body: LoginRequest, request: Request, response: Response):
        now = time.monotonic()
        failures[:] = [t for t in failures if now - t < FAILURE_WINDOW_SECONDS]
        if len(failures) >= MAX_FAILURES:
            raise HTTPException(status_code=429, detail="Muitas tentativas. Espere 15 minutos.")
        if not hmac.compare_digest(body.senha.encode(), password.encode()):
            failures.append(now)
            logger.warning("🔒 Wrong test page password")
            raise HTTPException(status_code=401, detail="Senha incorreta.")
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie(
            COOKIE, token, max_age=COOKIE_MAX_AGE, httponly=True, samesite="strict", secure=https,
            path="/teste",
        )

    @router.get("/teste/api/sessao")
    async def session(request: Request):
        require_login(request)
        return {"ok": True}

    @router.post("/teste/api/mensagem")
    async def message(body: MessageRequest, request: Request):
        require_login(request)
        return await sandbox(request).send(body.chatId, body.texto, body.nome)

    @router.post("/teste/api/encerrar")
    async def end(body: ChatRequest, request: Request):
        require_login(request)
        result = await sandbox(request).end_handoff(body.chatId)
        if result is None:
            raise HTTPException(status_code=404, detail="Este chat não está com atendente.")
        return result

    @router.post("/teste/api/anotacao", status_code=204)
    async def add_note(body: FeedbackRequest, request: Request):
        require_login(request)
        await sandbox(request).store.add_feedback(
            body.chatId, body.pergunta, body.resposta, body.avaliacao, body.comentario
        )

    @router.get("/teste/api/anotacoes")
    async def notes(request: Request):
        require_login(request)
        return await sandbox(request).store.list_feedback()

    return router
