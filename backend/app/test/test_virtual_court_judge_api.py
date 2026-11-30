"""V2 law check remains; judge decisions use the shared V3 route."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.exception_handlers import register_global_exception_handlers
from app.api.integrations.errors import register_integration_exception_handlers
from app.api.integrations.virtual_court.judge import router
from app.core.config import settings
from app.schemas.integrations.virtual_court import JudgeLawCheckResponseV2
from app.services.virtual_court import (
    JudgeConfigurationError, JudgeContextError, JudgeInvalidResponseError,
    JudgeTimeoutError, JudgeUnavailableError,
)


ROOT = Path(__file__).parent / "fixtures" / "judge_v2_split_endpoints"
PREFIX = "/api/v2/integrations/virtual-court"
LAW_ENDPOINT = PREFIX + "/judge/law-check"
REMOVED_ENDPOINTS = (PREFIX + "/judge/next-action", PREFIX + "/judge/decide")
HEADERS = {"Authorization": "Bearer test-only", "Content-Type": "application/json"}


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class LawService:
    def __init__(self, error=None):
        self.error = error
        self.requests = []

    async def check(self, body):
        self.requests.append(body)
        if self.error:
            raise self.error
        return JudgeLawCheckResponseV2(
            state_version=body.state_version, decision="NO_ACTION",
            speech="", pending_points=[],
        )


def client(service=None):
    app = FastAPI()
    app.state.container = SimpleNamespace(law_check_service=service or LawService())
    app.include_router(router, prefix=PREFIX)
    register_global_exception_handlers(app)
    register_integration_exception_handlers(app)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setattr(settings, "virtual_court_internal_service_token",
                        SecretStr("test-only"))


REQUEST_CASES = [case for case in load("manifest.json")["cases"]
                 if case["kind"] == "request" and case["endpoint"] == "law-check"]


@pytest.mark.parametrize("case", REQUEST_CASES, ids=lambda case: case["id"])
def test_law_check_request_validation(case):
    service = LawService()
    response = client(service).post(
        LAW_ENDPOINT, headers=HEADERS,
        content=(ROOT / case["file"]).read_bytes(),
    )
    assert response.status_code == (200 if case["valid"] else 422), response.text
    assert len(service.requests) == int(case["valid"])
    if not case["valid"]:
        assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_law_check_requires_internal_token():
    body = load("cases/law-ordinary-request.json")
    for headers in ({}, {"Authorization": "Bearer wrong"}):
        response = client().post(LAW_ENDPOINT, headers=headers, json=body)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTHENTICATION_FAILED"


def test_unconfigured_token_is_503(monkeypatch):
    monkeypatch.setattr(settings, "virtual_court_internal_service_token",
                        SecretStr(""))
    response = client().post(LAW_ENDPOINT, headers=HEADERS,
                             json=load("cases/law-ordinary-request.json"))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


@pytest.mark.parametrize("error,status,code", [
    (JudgeInvalidResponseError(params={"reason": "target_not_allowed",
                                       "field": "target"}), 502, "MODEL_RESPONSE_INVALID"),
    (JudgeContextError(params={"reason": "model_context_budget",
                               "field": "records"}), 422, "INVALID_REQUEST"),
    (JudgeConfigurationError(params={"reason": "agent_unavailable"}),
     503, "SERVICE_UNAVAILABLE"),
    (JudgeUnavailableError(), 503, "SERVICE_UNAVAILABLE"),
    (JudgeTimeoutError(params={"timeout": 120}), 504, "UPSTREAM_TIMEOUT"),
])
def test_law_check_error_mapping(error, status, code):
    response = client(LawService(error)).post(
        LAW_ENDPOINT, headers=HEADERS,
        json=load("cases/law-ordinary-request.json"),
    )
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


@pytest.mark.parametrize("endpoint", REMOVED_ENDPOINTS)
def test_removed_judge_routes_return_404(endpoint):
    assert client().post(endpoint, headers=HEADERS, json={}).status_code == 404


def test_main_exposes_only_current_judge_routes():
    from app.main import app

    paths = app.openapi()["paths"]
    assert LAW_ENDPOINT in paths
    assert all(endpoint not in paths for endpoint in REMOVED_ENDPOINTS)
    assert "/api/v3/integrations/virtual-court/civil/interaction/judge/decision" in paths
    assert "/api/v3/integrations/virtual-court/criminal/interaction/judge/decision" in paths
