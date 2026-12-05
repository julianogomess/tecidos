from atendimento_tecidos.graph.state import GraphState

REQUIRED_FIELDS = (
    ("professionalId", "Professional ID is required"),
    ("datetime", "Appointment datetime is required"),
    ("patientName", "Patient name is required"),
)


def _is_missing(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def missing_field_errors(state: GraphState) -> list[str]:
    return [msg for key, msg in REQUIRED_FIELDS if _is_missing(state.get(key))]


def missing_required_fields(state: GraphState, required: list[tuple[str, str]]) -> list[str]:
    return [msg for key, msg in required if _is_missing(state.get(key))]
