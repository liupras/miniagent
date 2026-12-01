"""TranscriptAPI V3 HTTP contract and integration-boundary behavior."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.exception_handlers import register_global_exception_handlers
from app.api.integrations.errors import register_integration_exception_handlers
from app.api.integrations.virtual_court.transcript import router
from app.core.config import settings
from app.schemas.integrations.virtual_court import TranscriptGenerateResponseV3
from app.services.virtual_court import (
    TranscriptConfigurationError,
    TranscriptContextError,
    TranscriptInvalidResponseError,
    TranscriptTimeoutError,
    TranscriptUnavailableError,
)


ROOT = Path(__file__).parent / "fixtures" / "transcript_v3"
PREFIX = "/api/v3/integrations/virtual-court"
ENDPOINT = PREFIX + "/common/transcript/generate"
HEADERS = {
    "Authorization": "Bearer test-only",
    "Content-Type": "application/json",
}


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class TranscriptServiceStub:
    def __init__(self, error=None):
        self.error = error
        self.requests = []

    async def generate(self, body):
        self.requests.append(body)
        if self.error:
            raise self.error
        return TranscriptGenerateResponseV3(
            stateVersion=body.stateVersion,
            records=[
                {"sequence": record.sequence, "text": record.text}
                for record in body.speechRecords
            ],
        )


def client(service=None):
    app = FastAPI()
    app.state.container = SimpleNamespace(
        transcript_service=service or TranscriptServiceStub()
    )
    app.include_router(router, prefix=PREFIX)
    register_global_exception_handlers(app)
    register_integration_exception_handlers(app)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setattr(
        settings,
        "virtual_court_internal_service_token",
        SecretStr("test-only"),
    )


REQUEST_CASES = [
    case
    for case in load("manifest.json")["cases"]
    if case["kind"] == "request"
]


@pytest.mark.parametrize("case", REQUEST_CASES, ids=lambda case: case["id"])
def test_frozen_requests_through_http_route(case):
    service = TranscriptServiceStub()
    response = client(service).post(
        ENDPOINT,
        headers=HEADERS,
        content=(ROOT / case["file"]).read_bytes(),
    )

    assert response.status_code == (200 if case["valid"] else 422), response.text
    assert len(service.requests) == int(case["valid"])
    if case["valid"]:
        assert response.json()["stateVersion"] == service.requests[0].stateVersion
    else:
        assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_route_requires_internal_service_token():
    body = load("cases/transcript-speech-request.json")
    for headers in ({}, {"Authorization": "Bearer wrong"}):
        response = client().post(ENDPOINT, headers=headers, json=body)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTHENTICATION_FAILED"


def test_unconfigured_internal_service_token_is_503(monkeypatch):
    monkeypatch.setattr(
        settings, "virtual_court_internal_service_token", SecretStr("")
    )
    response = client().post(
        ENDPOINT,
        headers=HEADERS,
        json=load("cases/transcript-speech-request.json"),
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


@pytest.mark.parametrize(
    "error,status,code,retryable",
    [
        (
            TranscriptInvalidResponseError(
                params={"reason": "schema_validation_failed", "field": "transcript"}
            ),
            502,
            "MODEL_RESPONSE_INVALID",
            True,
        ),
        (
            TranscriptContextError(
                params={"reason": "model_context_budget", "field": "records"}
            ),
            422,
            "INVALID_REQUEST",
            False,
        ),
        (
            TranscriptConfigurationError(params={"reason": "agent_unavailable"}),
            503,
            "SERVICE_UNAVAILABLE",
            False,
        ),
        (TranscriptUnavailableError(), 503, "SERVICE_UNAVAILABLE", True),
        (
            TranscriptTimeoutError(params={"timeout": 180}),
            504,
            "UPSTREAM_TIMEOUT",
            True,
        ),
    ],
)
def test_transcript_exception_mapping(error, status, code, retryable):
    response = client(TranscriptServiceStub(error)).post(
        ENDPOINT,
        headers=HEADERS,
        json=load("cases/transcript-speech-request.json"),
    )
    assert response.status_code == status
    payload = response.json()["error"]
    assert payload["code"] == code
    assert payload["retryable"] is retryable
    if error.params.get("reason"):
        assert payload["details"]["reason"] == error.params["reason"]


def test_openapi_has_minimal_transcript_contract():
    schema = client().get("/openapi.json").json()
    assert ENDPOINT in schema["paths"]
    components = schema["components"]["schemas"]
    assert set(components["TranscriptGenerateRequestV3"]["properties"]) == {
        "stateVersion", "caseRevisionId", "procedureId", "procedureRevisionId", "procedureName", "caseInfo", "participants", "speechRecords",
    }
    assert set(components["TranscriptGenerateResponseV3"]["properties"]) == {
        "stateVersion",
        "records",
    }


def test_main_and_container_register_transcript_components():
    from app.main import app as main_app

    assert ENDPOINT in main_app.openapi()["paths"]
    container_source = (
        Path(__file__).parents[1] / "core" / "service_container.py"
    ).read_text(encoding="utf-8")
    assert "self.transcript_service = TranscriptService(" in container_source


def test_route_logs_metadata_but_not_payloads():
    source = (
        Path(__file__).parents[1]
        / "api/integrations/virtual_court/transcript.py"
    ).read_text(encoding="utf-8")
    assert "[TranscriptV3]" in source
    assert "material_codepoints" in source
    assert "model_dump_json" not in source


@pytest.mark.parametrize("legacy_field", ["phase", "step_id"])
def test_legacy_record_fields_are_rejected_before_generation(legacy_field):
    service = TranscriptServiceStub()
    body = load("cases/transcript-speech-request.json")
    body["speechRecords"][0][legacy_field] = "legacy"
    response = client(service).post(ENDPOINT, headers=HEADERS, json=body)
    assert response.status_code == 422
    assert service.requests == []


def test_arbitrary_configured_names_pass_through_without_regrouping():
    service = TranscriptServiceStub()
    body = load("cases/transcript-speech-request.json")
    for index, record in enumerate(body["speechRecords"]):
        record.update(stageName="自定义阶段", stepName=f"步骤{index}", segmentName="同名环节")
    response = client(service).post(ENDPOINT, headers=HEADERS, json=body)
    assert response.status_code == 200
    assert [item.sequence for item in service.requests[0].speechRecords] == [1, 2, 3]
    assert all(item.stageName == "自定义阶段" for item in service.requests[0].speechRecords)
    assert all(item.segmentName == "同名环节" for item in service.requests[0].speechRecords)
