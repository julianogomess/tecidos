import logging
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, StringConstraints

from atendimento_tecidos.report import REPORT_PATH
from atendimento_tecidos.scenarios import DEMO_SCENARIOS
from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE

logger = logging.getLogger(__name__)

INDEX_PATH = Path(__file__).resolve().parent / "static" / "index.html"
REPORT_MISSING = "Relatório ainda não gerado. Rode: uv run python -m atendimento_tecidos.report"


class ChatRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    sessionId: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None


def create_app(graph=None, report_path: Path | None = None) -> FastAPI:
    if graph is None:
        from atendimento_tecidos.graph.factory import build_graph

        graph = build_graph()

    report_file = Path(report_path) if report_path is not None else REPORT_PATH
    app = FastAPI()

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
    async def chat(body: ChatRequest):
        try:
            # sem sessionId, cada pergunta usa uma sessão nova (sem memória)
            thread_id = f"chat:{body.sessionId or uuid.uuid4()}"
            result = await graph.ainvoke(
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
