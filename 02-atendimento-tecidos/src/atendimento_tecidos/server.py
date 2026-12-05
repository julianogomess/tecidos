import logging
from typing import Annotated

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, StringConstraints

from atendimento_tecidos.texts import GENERIC_ERROR_MESSAGE

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def create_app(graph=None) -> FastAPI:
    if graph is None:
        from atendimento_tecidos.graph.factory import build_graph

        graph = build_graph()

    app = FastAPI()

    @app.post("/chat")
    async def chat(body: ChatRequest):
        try:
            result = await graph.ainvoke({"messages": [HumanMessage(body.question)]})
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
