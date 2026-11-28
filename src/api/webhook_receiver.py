"""FastAPI webhook receiver: the entry point for external applications.

Run locally:
    uvicorn src.api.webhook_receiver:app --reload --port 8000
"""

import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from config.settings import Settings, get_settings
from src.api.schemas import (
    ErrorResponse,
    EventAcceptedResponse,
    EventPayload,
    HealthResponse,
)
from src.utils.logger import get_logger, setup_logging

settings = get_settings()
setup_logging(settings.log_level, settings.log_dir)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.inbound_api_key is None:
        logger.warning("inbound_auth_disabled", extra={"hint": "set INBOUND_API_KEY in .env"})
    logger.info("app_started", extra={"app": settings.app_name, "env": settings.app_env})
    yield
    logger.info("app_stopped")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Receives events from external systems and routes them to Microsoft Teams channels.",
    lifespan=lifespan,
)


class APIError(Exception):
    def __init__(self, status_code: int, error_code: str, message: str):
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


def _error(request: Request, status_code: int, code: str, message: str, details=None) -> JSONResponse:
    body = ErrorResponse(
        error_code=code,
        message=message,
        details=details,
        request_id=getattr(request.state, "request_id", None),
    )
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


# --------------------------------------------------------------------------- #
# Middleware: request ID + access log
# --------------------------------------------------------------------------- #
@app.middleware("http")
async def request_context(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID", str(uuid4()))
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    logger.info(
        "http_request",
        extra={
            "request_id": request.state.request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round((time.perf_counter() - start) * 1000, 2),
        },
    )
    return response


# --------------------------------------------------------------------------- #
# Exception handlers: every error returns the same ErrorResponse shape
# --------------------------------------------------------------------------- #
@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    # Body that isn't valid JSON at all is a client syntax error (400);
    # well-formed JSON that fails schema rules is unprocessable (422).
    if any(err.get("type") == "json_invalid" for err in errors):
        logger.warning("malformed_json", extra={"request_id": request.state.request_id})
        return _error(request, 400, "MALFORMED_JSON", "Request body is not valid JSON.")

    simplified = [
        {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "issue": err["msg"]}
        for err in errors
    ]
    logger.warning(
        "payload_validation_failed",
        extra={"request_id": request.state.request_id, "errors": simplified},
    )
    return _error(request, 422, "VALIDATION_ERROR", "Payload failed validation.", simplified)


@app.exception_handler(APIError)
async def api_error_handler(request: Request, exc: APIError):
    return _error(request, exc.status_code, exc.error_code, exc.message)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    return _error(request, exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    logger.exception("unhandled_error", extra={"request_id": request.state.request_id})
    return _error(request, 500, "INTERNAL_ERROR", "An unexpected error occurred.")


# --------------------------------------------------------------------------- #
# Dependencies
# --------------------------------------------------------------------------- #
def verify_api_key(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    settings: Settings = Depends(get_settings),
) -> None:
    """Reject callers that don't present the shared inbound API key."""
    if settings.inbound_api_key is None:
        return
    if x_api_key is None:
        raise APIError(401, "MISSING_API_KEY", "X-API-Key header is required.")
    # compare_digest avoids leaking key contents through response timing
    if not secrets.compare_digest(x_api_key, settings.inbound_api_key.get_secret_value()):
        raise APIError(403, "INVALID_API_KEY", "X-API-Key is not valid.")


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )


@app.post(
    "/api/v1/events",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=EventAcceptedResponse,
    responses={
        400: {"model": ErrorResponse, "description": "Malformed JSON"},
        401: {"model": ErrorResponse, "description": "Missing API key"},
        403: {"model": ErrorResponse, "description": "Invalid API key"},
        422: {"model": ErrorResponse, "description": "Payload validation failed"},
    },
    dependencies=[Depends(verify_api_key)],
    tags=["Events"],
)
async def receive_event(event: EventPayload, request: Request) -> EventAcceptedResponse:
    """Accept an event from an external system.

    Returns 202 because delivery to Teams happens asynchronously in later
    phases: the caller is told "we have it", not "it's already in Teams".
    """
    logger.info(
        "event_received",
        extra={
            "request_id": request.state.request_id,
            "event_id": event.event_id,
            "source": event.source.value,
            "event_type": event.event_type,
            "priority": event.priority.value,
            "payload": event.model_dump(mode="json"),
        },
    )
    # Phase 2+: hand off to MessageProcessor -> MessageRouter -> TeamsNotifier.
    return EventAcceptedResponse(
        event_id=event.event_id,
        source=event.source,
        event_type=event.event_type,
        priority=event.priority,
        received_at=datetime.now(timezone.utc),
    )
