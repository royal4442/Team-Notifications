import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from config.settings import Settings, get_settings
from src.api.webhook_receiver import app

TEST_API_KEY = "test-api-key"


@pytest.fixture
def client():
    """TestClient with a known API key, independent of the developer's .env."""
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, inbound_api_key=SecretStr(TEST_API_KEY)
    )
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers():
    return {"X-API-Key": TEST_API_KEY}


@pytest.fixture
def valid_payload():
    return {
        "source": "DataPipeline",
        "event_type": "PIPELINE_FAILURE",
        "priority": "HIGH",
        "message": "Customer data pipeline failed",
        "timestamp": "2026-11-09T10:30:00",
    }
