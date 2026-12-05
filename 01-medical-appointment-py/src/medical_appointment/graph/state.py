from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class GraphState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    patientName: str
    intent: Literal["schedule", "cancel", "unknown"]
    professionalId: int
    professionalName: str
    datetime: str
    reason: str
    actionSuccess: bool
    actionError: str
    appointmentData: Any
    error: str
