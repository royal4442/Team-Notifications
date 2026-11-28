"""Request/response models for the webhook API.

Pydantic validates every incoming payload against these models. Anything that
doesn't match (missing field, wrong type, unknown source ...) is rejected
before it reaches the processing engine.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SourceSystem(str, Enum):
    DATA_PIPELINE = "DataPipeline"
    JENKINS = "Jenkins"
    PYTHON_AUTOMATION = "PythonAutomation"
    APP_MONITORING = "AppMonitoring"
    DATA_QUALITY = "DataQuality"


class Priority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class EventPayload(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "source": "DataPipeline",
                "event_type": "PIPELINE_FAILURE",
                "priority": "HIGH",
                "message": "Customer data pipeline failed",
                "timestamp": "2026-11-09T10:30:00",
                "details": {
                    "pipeline": "Customer Data Pipeline",
                    "source_system": "SQL Server",
                    "target_system": "Snowflake",
                    "failed_records": 25,
                    "error": "Data reconciliation mismatch",
                },
            }
        },
    )

    event_id: str = Field(
        default_factory=lambda: str(uuid4()),
        min_length=1,
        max_length=100,
        description="Caller-supplied idempotency key. Generated if omitted.",
    )
    source: SourceSystem
    event_type: str = Field(..., min_length=3, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")
    priority: Priority = Priority.MEDIUM
    message: str = Field(..., min_length=1, max_length=4000)
    timestamp: datetime
    details: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value.strip()


class EventAcceptedResponse(BaseModel):
    status: str = "accepted"
    event_id: str
    source: SourceSystem
    event_type: str
    priority: Priority
    received_at: datetime


class ErrorResponse(BaseModel):
    status: str = "error"
    error_code: str
    message: str
    details: Optional[Any] = None
    request_id: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    environment: str
