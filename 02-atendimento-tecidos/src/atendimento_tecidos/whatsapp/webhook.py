import hmac
import json
import logging

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from atendimento_tecidos.config import WhatsAppConfig
from atendimento_tecidos.whatsapp.parsing import parse_webhook, verify_signature

logger = logging.getLogger(__name__)


def create_webhook_router(config: WhatsAppConfig) -> APIRouter:
    """Rotas da WhatsApp Cloud API. O handler vem de request.app.state.handler."""
    router = APIRouter()

    @router.get("/webhook")
    async def verify(request: Request):
        params = request.query_params
        token = params.get("hub.verify_token", "")
        if params.get("hub.mode") == "subscribe" and hmac.compare_digest(token, config.verify_token):
            return PlainTextResponse(params.get("hub.challenge", ""))
        logger.warning("⛔ Webhook verification refused")
        return PlainTextResponse("Forbidden", status_code=403)

    @router.post("/webhook")
    async def receive(request: Request, background: BackgroundTasks):
        raw = await request.body()
        if not verify_signature(raw, request.headers.get("X-Hub-Signature-256"), config.app_secret):
            logger.warning("⛔ Webhook with invalid signature refused")
            return PlainTextResponse("Forbidden", status_code=403)
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("⚠️  Webhook body is not JSON; ignored")
            return JSONResponse({"status": "ignored"})
        handler = request.app.state.handler
        for message in parse_webhook(payload):
            background.add_task(handler.handle, message)
        # responde na hora; o processamento segue em segundo plano
        return JSONResponse({"status": "ok"})

    return router
