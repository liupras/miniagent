"""Civil and criminal participant routes share one public contract."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.integrations.virtual_court.criminal_interaction import router as criminal_router
from app.api.integrations.virtual_court.investigation import router as civil_router
from app.core.config import settings
from app.schemas.integrations.virtual_court.participant_interaction import ParticipantInteractionRequest


FIXTURES = Path(__file__).parent / "fixtures"
PREFIX = "/api/v3/integrations/virtual-court"


def civil_body(speech: bool):
    name = "civil-speech" if speech else "civil-civil_investigation-intent"
    return json.loads((FIXTURES / "unified_trial" / (name+".json")).read_text(encoding="utf-8"))


def criminal_body(speech: bool, summary: bool = False, role: str = "prosecutor"):
    name = "criminal-summary-prosecutor" if summary else "criminal-witness" if speech and role == "witness" else "criminal-speech" if speech else "criminal-criminal_investigation-intent"
    source = json.loads((FIXTURES / "unified_trial" / (name+".json")).read_text(encoding="utf-8"))
    person = next(p for p in source["caseContent"]["participants"] if p["role"] == role)
    source["targetParticipantId"] = person["participantId"]
    source["targetRoleId"] = role
    return source


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "virtual_court_internal_service_token", SecretStr("test-only"))

    class CivilService:
        async def intent(self, body):
            assert body.participant_id == body.caseContent["civil"]["claims"][0]["claimantParticipantId"]
            return SimpleNamespace(decision="pass")

        async def speech(self, body):
            assert body.turn_id == body.investigation.activeTurn.turnId
            return SimpleNamespace(speech="被告发表意见。")

    class CriminalService:
        async def run(self, body):
            if body.targetRoleId == "witness":
                assert body.operation == "witness_speech"
            return SimpleNamespace(result=(
                {"decision": "pass"} if body.operation == "intent" else
                {"speech": "公诉人发表意见。", "evidenceGroupIds": []}))

    app = FastAPI()
    app.state.container = SimpleNamespace(
        investigation_agent_service=CivilService(),
        criminal_interaction_service=CriminalService())
    app.include_router(civil_router, prefix=PREFIX)
    app.include_router(criminal_router, prefix=PREFIX)
    return TestClient(app)


@pytest.mark.parametrize("domain,body", [
    ("civil", civil_body(False)), ("criminal", criminal_body(False)),
])
def test_intent_route(client, domain, body):
    result = client.post(f"{PREFIX}/{domain}/interaction/participant/intent",
                         json=body, headers={"Authorization": "Bearer test-only"})
    assert result.status_code == 200, result.text
    assert result.json() == {
        "callId": body["callId"], "roomEpoch": body["roomEpoch"],
        "stepRunId": body["stepRunId"],
        "sourceStateVersion": body["sourceStateVersion"],
        "investigationId": body["investigationId"],
        "decisionRevision": body["decisionRevision"],
        "result": {"decision": "pass"},
    }


@pytest.mark.parametrize("domain,body", [
    ("civil", civil_body(True)), ("criminal", criminal_body(True)),
    ("criminal", criminal_body(True, summary=True)),
    ("criminal", criminal_body(True, role="witness")),
])
def test_speech_route(client, domain, body):
    result = client.post(f"{PREFIX}/{domain}/interaction/participant/speech",
                         json=body, headers={"Authorization": "Bearer test-only"})
    assert result.status_code == 200, result.text
    assert result.json()["turnId"] == body["turnId"]
    assert result.json()["result"]["evidenceGroupIds"] == []


def test_shared_contract_rejects_old_fields_and_bad_turn(client):
    body = civil_body(True)
    body["turnId"] = "wrong"
    assert client.post(f"{PREFIX}/civil/interaction/participant/speech", json=body,
                       headers={"Authorization": "Bearer test-only"}).status_code == 422
    body = civil_body(False)
    body["participant_id"] = body["targetParticipantId"]
    assert client.post(f"{PREFIX}/civil/interaction/participant/intent", json=body,
                       headers={"Authorization": "Bearer test-only"}).status_code == 422
    assert client.post(f"{PREFIX}/civil/investigation/participant/intent", json=body,
                       headers={"Authorization": "Bearer test-only"}).status_code == 404
    criminal = criminal_body(False)
    assert client.post(f"{PREFIX}/civil/interaction/participant/intent", json=criminal,
                       headers={"Authorization": "Bearer test-only"}).status_code == 422
    assert client.post(f"{PREFIX}/criminal/interaction/participant/intent", json=civil_body(False),
                       headers={"Authorization": "Bearer test-only"}).status_code == 422


def test_shared_request_is_strict():
    body = criminal_body(False)
    assert ParticipantInteractionRequest.model_validate(body).caseContent


@pytest.mark.parametrize("path", [
    "/criminal/interaction",
    "/civil/investigation/participant/intent",
    "/civil/investigation/participant/speech",
    "/investigation/participant/intent",
    "/investigation/participant/speech",
])
def test_removed_routes_return_404(client, path):
    assert client.post(PREFIX + path, json={}, headers={
        "Authorization": "Bearer test-only"}).status_code == 404


def test_witness_cannot_request_floor_or_give_party_summary(client):
    headers = {"Authorization": "Bearer test-only"}
    intent = criminal_body(False, role="witness")
    assert client.post(f"{PREFIX}/criminal/interaction/participant/intent",
                       json=intent, headers=headers).status_code == 422
    summary = criminal_body(True, summary=True, role="witness")
    assert client.post(f"{PREFIX}/criminal/interaction/participant/speech",
                       json=summary, headers=headers).status_code == 422
