import asyncio
import contextlib
import html
import logging
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, StringConstraints

from atendimento_tecidos.config import Settings, WhatsAppConfig, load_settings, load_whatsapp_config
from atendimento_tecidos.report import REPORT_PATH
from atendimento_tecidos.scenarios import DEMO_SCENARIOS
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE
from atendimento_tecidos.whatsapp.webhook import create_webhook_router

logger = logging.getLogger(__name__)

INDEX_PATH = Path(__file__).resolve().parent / "static" / "index.html"
PRIVACY_PATH = Path(__file__).resolve().parent / "static" / "privacidade.html"
RETENTION_DAYS = 90
PURGE_EVERY_SECONDS = 24 * 60 * 60
REPORT_MISSING = "Relatório ainda não gerado. Rode: uv run python -m atendimento_tecidos.report"


class ChatRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    sessionId: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None


@contextlib.asynccontextmanager
async def _production_lifespan(app: FastAPI):
    """Abre banco e checkpointer, monta o grafo com memória e, se houver config, o WhatsApp."""
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from atendimento_tecidos.config import load_config, load_staff
    from atendimento_tecidos.services.openrouter_service import OpenRouterService
    from atendimento_tecidos.services.summarizer import ConversationSummarizer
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
        app.state.publisher = await stack.enter_async_context(_content_from_database(storage / "app.db"))
        if settings.portal_password:
            app.state.ingest = await stack.enter_async_context(_ingest_service(app.state.publisher, storage))
        checkpointer = await stack.enter_async_context(
            AsyncSqliteSaver.from_conn_string(str(storage / "checkpoints.db"))
        )
        await _purge(store, checkpointer)
        purge_task = asyncio.create_task(_purge_daily(store, checkpointer))
        stack.callback(purge_task.cancel)
        staff = load_staff()
        app.state.graph = build_graph(
            checkpointer=checkpointer, store=store, staff=staff, knowledge=app.state.publisher.indexer,
        )
        config: WhatsAppConfig | None = app.state.whatsapp_config
        summarizer = None
        if config is not None or settings.test_password:
            summarizer = ConversationSummarizer(OpenRouterService(load_config()), store)
        if settings.test_password:
            from atendimento_tecidos.sandbox import Sandbox

            app.state.sandbox = Sandbox.build(app.state.graph, store, staff, settings, summarizer)
            logger.info("🧪 Test page ready at /teste")
        if config is not None:
            client = WhatsAppClient(config)
            stack.push_async_callback(client.aclose)
            app.state.handler = MessageHandler(app.state.graph, store, client, staff, settings, summarizer)
            logger.info("📱 WhatsApp webhook ready at /webhook")
        yield


@contextlib.asynccontextmanager
async def _content_from_database(db_path: Path):
    """O conteúdo em vigor vem das versões publicadas no banco (a primeira carga vem dos arquivos)."""
    from atendimento_tecidos.config import load_portal_configs
    from atendimento_tecidos.content import content_dir, get_content, load_content
    from atendimento_tecidos.portal.knowledge import KnowledgeIndex
    from atendimento_tecidos.portal.publisher import Publisher
    from atendimento_tecidos.portal.repository import PortalRepository
    from atendimento_tecidos.services.openrouter_service import OpenRouterService

    repo = await PortalRepository.open(db_path)
    try:
        configs = load_portal_configs()
        # sem chave do OpenRouter, as notas são indexadas só pelo texto (sem palavras-chave geradas)
        knowledge = KnowledgeIndex(repo, OpenRouterService(configs[0]) if configs else None)
        publisher = Publisher(repo, knowledge)
        if await publisher.ensure_initial(load_content(content_dir()), _read_empresa(content_dir())):
            logger.info("📦 Content imported from %s into the database", content_dir().name)
        version = await publisher.load_current()
        logger.info("📚 Content version %d in force", version)
        notes = get_content().notes
        if notes and await knowledge.is_empty():
            try:
                await knowledge.rebuild(notes)
                logger.info("🔎 Knowledge index rebuilt (%d note(s))", len(notes))
            except Exception as exc:  # noqa: BLE001
                logger.error("❌ Knowledge index rebuild failed: %s", exc)
        yield publisher
    finally:
        await repo.close()


@contextlib.asynccontextmanager
async def _ingest_service(publisher, storage: Path):
    """Agente de entrada do portal; None (o portal edita só à mão) sem chave do OpenRouter."""
    from atendimento_tecidos.config import load_portal_configs
    from atendimento_tecidos.ingest.graph import build_ingest_graph
    from atendimento_tecidos.ingest.service import IngestService
    from atendimento_tecidos.services.openrouter_service import OpenRouterService

    configs = load_portal_configs()
    if configs is None:
        logger.warning("⚠️  OPENROUTER_API_KEY not set: portal file reading disabled")
        yield None
        return
    text_config, vision_config = configs
    graph = build_ingest_graph(OpenRouterService(text_config), OpenRouterService(vision_config))
    service = IngestService(publisher.repo, graph, storage / "portal" / "fontes")
    await service.start()
    logger.info("🗂️  Portal ready at /portal (reader: %s)", text_config.models[0])
    try:
        yield service
    finally:
        await service.stop()


def _read_empresa(directory: Path) -> dict | None:
    import json

    path = directory / "empresa.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        logger.warning("⚠️  empresa.json inválido; ignorado")
        return None
    return data if isinstance(data, dict) else None


async def _purge(store, checkpointer) -> None:
    """Apaga dados com mais de RETENTION_DAYS, inclusive o histórico das sessões expiradas."""
    expired = await store.purge_older_than(RETENTION_DAYS)
    for thread_id in expired:
        await checkpointer.adelete_thread(thread_id)
    logger.info("🧹 Old data purged (> %d days, %d conversation(s))", RETENTION_DAYS, len(expired))


async def _purge_daily(store, checkpointer) -> None:
    while True:
        await asyncio.sleep(PURGE_EVERY_SECONDS)
        try:
            await _purge(store, checkpointer)
        except Exception as exc:  # noqa: BLE001
            logger.error("❌ Purge failed: %s", exc)


def _privacy_html() -> str:
    from atendimento_tecidos.content import get_content

    store = get_content().store
    page = PRIVACY_PATH.read_text(encoding="utf-8")
    email = store["emailPrivacidade"]
    if email:
        safe = html.escape(email)
        contact = f'escrevendo para <a href="mailto:{safe}">{safe}</a>'
    else:
        link, shown = html.escape(store["whatsappLink"]), html.escape(store["whatsappExibicao"])
        contact = f'pelo WhatsApp da loja, <a href="{link}">{shown}</a>'
    return page.replace("{{NOME}}", html.escape(store["nome"])).replace("{{CONTATO}}", contact)


def create_app(
    graph=None,
    report_path: Path | None = None,
    *,
    handler=None,
    whatsapp_config: WhatsAppConfig | None = None,
    settings: Settings | None = None,
    sandbox=None,
    publisher=None,
) -> FastAPI:
    """Sem `graph`, monta tudo a partir do ambiente (produção); com `graph`, usa o que foi dado (testes).

    As rotas de demonstração (/, /api/*, /chat) só existem com settings.enable_demo; no modo de
    teste sem settings, a demo fica ligada.
    """
    production = graph is None
    if production:
        whatsapp_config = load_whatsapp_config()
        settings = settings or load_settings()
    elif settings is None:
        settings = Settings(enable_demo=True)

    report_file = Path(report_path) if report_path is not None else REPORT_PATH
    app = FastAPI(lifespan=_production_lifespan if production else None)
    app.state.graph = graph
    app.state.handler = handler
    app.state.settings = settings
    app.state.whatsapp_config = whatsapp_config
    app.state.sandbox = sandbox
    app.state.publisher = publisher
    app.state.ingest = None
    if whatsapp_config is not None:
        app.include_router(create_webhook_router(whatsapp_config))

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/privacidade")
    async def privacy():
        return HTMLResponse(_privacy_html())

    if settings.test_password:
        from atendimento_tecidos.sandbox import create_sandbox_router

        app.include_router(create_sandbox_router(settings.test_password))

    if settings.portal_password:
        from atendimento_tecidos.portal.router import create_portal_router

        app.include_router(create_portal_router(settings.portal_password))

    if settings.enable_demo:
        _add_demo_routes(app, report_file)
    return app


def _add_demo_routes(app: FastAPI, report_file: Path) -> None:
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

