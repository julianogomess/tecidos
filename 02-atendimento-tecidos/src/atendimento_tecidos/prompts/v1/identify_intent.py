import datetime as dt
import json
from typing import Literal

from pydantic import BaseModel, Field

from atendimento_tecidos.utils.dates import to_js_iso


class IntentSchema(BaseModel):
    intent: Literal["schedule", "cancel", "unknown"] = Field(description="The user intent")
    professionalId: int | None = Field(default=None, description="ID of the medical professional")
    professionalName: str | None = Field(default=None, description="Name of the medical professional")
    datetime: str | None = Field(default=None, description="Appointment date and time in ISO format")
    patientName: str | None = Field(default=None, description="Patient name extracted from question")
    reason: str | None = Field(
        default=None, description="Reason for appointment (for scheduling)"
    )


def get_system_prompt(professionals: list[dict]) -> str:
    return json.dumps(
        {
            "role": "Intent Classifier for Medical Appointments",
            "task": "Identify user intent and extract all appointment-related details",
            "professionals": [
                {"id": p["id"], "name": p["name"], "specialty": p["specialty"]}
                for p in professionals
            ],
            "current_date": to_js_iso(dt.datetime.now(dt.timezone.utc)),
            "rules": {
                "schedule": {
                    "description": "User wants to book/schedule a new appointment",
                    "keywords": ["schedule", "book", "appointment", "I want to", "make an appointment"],
                    "required_fields": ["professionalId", "datetime", "patientName"],
                    "optional_fields": ["reason"],
                },
                "cancel": {
                    "description": "User wants to cancel an existing appointment",
                    "keywords": ["cancel", "remove", "delete", "cancel my appointment"],
                    "required_fields": ["professionalId", "datetime", "patientName"],
                },
                "unknown": {
                    "description": "Anything not related to scheduling or cancelling appointments",
                    "examples": ["weather questions", "general info", "unrelated queries"],
                },
            },
            "extraction_instructions": {
                "professionalId": "Match the professional name mentioned in the question to the ID from the professionals list. Use fuzzy matching.",
                "professionalName": "Extract the professional name as mentioned by the user",
                "datetime": "Parse relative dates (today, tomorrow) and times. Convert to ISO format. Use current_date as reference.",
                "patientName": "Extract the patient name from the question or context",
                "reason": "Extract the reason/purpose for the appointment (only for scheduling)",
            },
            "examples": [
                {
                    "input": "I want to schedule with Dr. Alicio da Silva for tomorrow at 4pm for a check-up",
                    "output": {
                        "intent": "schedule",
                        "professionalId": 1,
                        "professionalName": "Dr. Alicio da Silva",
                        "datetime": "2026-02-12T16:00:00.000Z",
                        "reason": "check-up",
                    },
                },
                {
                    "input": "Cancel my appointment with Dr. Ana Pereira today at 11am",
                    "output": {
                        "intent": "cancel",
                        "professionalId": 2,
                        "professionalName": "Dr. Ana Pereira",
                        "datetime": "2026-02-11T11:00:00.000Z",
                    },
                },
                {"input": "What is the weather today?", "output": {"intent": "unknown"}},
            ],
        },
        ensure_ascii=False,
    )


def get_user_prompt_template(question: str) -> str:
    return json.dumps(
        {
            "question": question,
            "instructions": [
                "Carefully analyze the question to determine the user intent",
                "Extract all relevant appointment details",
                "Convert dates and times to ISO format",
                "Match professional names to their IDs",
                "Return only the fields that are present in the question",
            ],
        },
        ensure_ascii=False,
    )
