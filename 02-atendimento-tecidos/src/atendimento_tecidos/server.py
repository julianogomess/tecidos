import contextlib
import logging
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, StringConstraints

from atendimento_tecidos.config import Settings, WhatsAppConfig, load_settings, load_whatsapp_config
from atendimento_tecidos.report import REPORT_PATH
from atendimento_tecidos.scenarios import DEMO_SCENARIOS
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE
from atendimento_tecidos.whatsapp.webhook import create_webhook_router

logger = logging.getLogger(__name__)

INDEX_PATH = Path(__file__).resolve().parent / "static" / "index.html"
REPORT_MISSING = "Relatório ainda não gerado. Rode: uv run python -m atendimento_tecidos.report"


class ChatRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    sessionId: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None


@contextlib.asynccontextmanager
async def _production_lifespan(app: FastAPI):
    """Abre banco e checkpointer, monta o grafo com memória e, se houver config, o WhatsApp."""
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from atendimento_tecidos.config import load_staff
    from atendimento_tecidos.graph.factory import build_graph
    from atendimento_tecidos.services.whatsapp_client import WhatsAppClient
    from atendimento_tecidos.storage import Store
    from atendimento_tecidos.whatsapp.handler import MessageHandler

    settings: Settings = app.state.settings
    storage = Path(settings.storage_dir)
    storage.mkdir(parents=True, exist_ok=True)
    async with contextlib.AsyncExitStack() as stack:
        store = await Store.open(storage / "app.db")
        stack.push_async_callback(store.close)
        checkpointer = await stack.enter_async_context(
            AsyncSqliteSaver.from_conn_string(str(storage / "checkpoints.db"))
        )
        staff = load_staff()
        app.state.graph = build_graph(checkpointer=checkpointer, store=store, staff=staff)
        config: WhatsAppConfig | None = app.state.whatsapp_config
        if config is not None:
            client = WhatsAppClient(config)
            stack.push_async_callback(client.aclose)
            app.state.handler = MessageHandler(app.state.graph, store, client, staff, settings)
            logger.info("📱 WhatsApp webhook ready at /webhook")
        yield


def create_app(
    graph=None,
    report_path: Path | None = None,
    *,
    handler=None,
    whatsapp_config: WhatsAppConfig | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Sem `graph`, monta tudo a partir do ambiente (produção); com `graph`, usa o que foi dado (testes)."""
    production = graph is None
    if production:
        whatsapp_config = load_whatsapp_config()
        settings = settings or load_settings()

    report_file = Path(report_path) if report_path is not None else REPORT_PATH
    app = FastAPI(lifespan=_production_lifespan if production else None)
    app.state.graph = graph
    app.state.handler = handler
    app.state.settings = settings or Settings()
    app.state.whatsapp_config = whatsapp_config
    if whatsapp_config is not None:
        app.include_router(create_webhook_router(whatsapp_config))

    @app.get("/")
    async def index():
        return FileResponse(INDEX_PATH, media_type="text/html")

    @app.get("/api/scenarios")
    async def scenarios():
        return DEMO_SCENARIOS

    @app.get("/api/test-report")
    async def test_report():
        if not report_file.is_file():
            return JSONResponse(status_code=404, content={"error": REPORT_MISSING})
        return FileResponse(report_file, media_type="application/json")

    @app.post("/chat")
    async def chat(body: ChatRequest, request: Request):
        try:
            # sem sessionId, cada pergunta usa uma sessão nova (sem memória)
            thread_id = f"chat:{body.sessionId or uuid.uuid4()}"
            result = await request.app.state.graph.ainvoke(
                {"messages": [HumanMessage(body.question)]},
                {"configurable": {"thread_id": thread_id}},
            )
            response = {k: v for k, v in result.items() if k != "messages"}
            response["messages"] = [
                {"type": m.type, "content": m.content} for m in result.get("messages", [])
            ]
            return response
        except Exception:  # noqa: BLE001
            logger.exception("❌ Error processing request")
            return JSONResponse(
                status_code=500,
                content={"error": GENERIC_ERROR_MESSAGE},
            )

    return app
