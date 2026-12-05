import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    question: str = Field(min_length=10)


def create_app(graph=None) -> FastAPI:
    if graph is None:
        from medical_appointment.graph.factory import build_graph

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
                content={"error": "An error occurred while processing your request."},
            )

    return app
