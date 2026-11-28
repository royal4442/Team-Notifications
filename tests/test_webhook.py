import pytest

EVENTS_URL = "/api/v1/events"

pytestmark = pytest.mark.api


def test_health_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_valid_event_is_accepted(client, auth_headers, valid_payload):
    response = client.post(EVENTS_URL, json=valid_payload, headers=auth_headers)

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "accepted"
    assert body["source"] == "DataPipeline"
    assert body["event_type"] == "PIPELINE_FAILURE"
    assert body["event_id"]
    assert response.headers["X-Request-ID"]


def test_caller_supplied_event_id_is_preserved(client, auth_headers, valid_payload):
    valid_payload["event_id"] = "pipeline-run-42"
    response = client.post(EVENTS_URL, json=valid_payload, headers=auth_headers)
    assert response.json()["event_id"] == "pipeline-run-42"


def test_priority_defaults_to_medium(client, auth_headers, valid_payload):
    del valid_payload["priority"]
    response = client.post(EVENTS_URL, json=valid_payload, headers=auth_headers)
    assert response.status_code == 202
    assert response.json()["priority"] == "MEDIUM"


def test_missing_api_key_returns_401(client, valid_payload):
    response = client.post(EVENTS_URL, json=valid_payload)
    assert response.status_code == 401
    assert response.json()["error_code"] == "MISSING_API_KEY"


def test_wrong_api_key_returns_403(client, valid_payload):
    response = client.post(EVENTS_URL, json=valid_payload, headers={"X-API-Key": "wrong"})
    assert response.status_code == 403
    assert response.json()["error_code"] == "INVALID_API_KEY"


def test_malformed_json_returns_400(client, auth_headers):
    response = client.post(
        EVENTS_URL,
        content='{"source": "DataPipeline", ',
        headers={**auth_headers, "Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["error_code"] == "MALFORMED_JSON"


@pytest.mark.parametrize(
    "field, value",
    [
        ("source", "UnknownSystem"),
        ("priority", "URGENT"),
        ("event_type", "pipeline failure"),
        ("message", "   "),
        ("timestamp", "not-a-date"),
    ],
)
def test_invalid_field_values_return_422(client, auth_headers, valid_payload, field, value):
    valid_payload[field] = value
    response = client.post(EVENTS_URL, json=valid_payload, headers=auth_headers)

    assert response.status_code == 422
    body = response.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert any(err["field"] == field for err in body["details"])


@pytest.mark.parametrize("missing", ["source", "event_type", "message", "timestamp"])
def test_missing_required_field_returns_422(client, auth_headers, valid_payload, missing):
    del valid_payload[missing]
    response = client.post(EVENTS_URL, json=valid_payload, headers=auth_headers)
    assert response.status_code == 422


def test_unknown_field_is_rejected(client, auth_headers, valid_payload):
    valid_payload["unexpected"] = "value"
    response = client.post(EVENTS_URL, json=valid_payload, headers=auth_headers)
    assert response.status_code == 422


def test_unknown_route_returns_404_in_standard_shape(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.json()["status"] == "error"
