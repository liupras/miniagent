"""The same judge consultation rules apply to civil, criminal investigation and debate."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic import SecretStr

from app.api.integrations.virtual_court.interaction_judge import router
from app.api.integrations.virtual_court.investigation import router as investigation_router
from app.core.config import settings
from app.runtime.agent.execution import AgentExecution
from app.services.virtual_court.interaction_judge_service import (
    InteractionJudgeService, model_input,
)

from app.schemas.integrations.virtual_court.interaction_judge import JudgeDecisionRequest
from app.services.virtual_court.exceptions import InvestigationInvalidResponseError
from app.services.virtual_court.interaction_judge_validator import (
    bind_judge_decision, validate_judge_decision,
)


def request(mode="civil_investigation", scope="request", *, pending=True):
    criminal = mode.startswith("criminal_")
    first_role = "prosecutor" if criminal else "plaintiff"
    second_role = "defense_counsel" if criminal else "defendant"
    kinds = (["debate_statement", "rebuttal"] if mode == "criminal_debate"
             else ["statement", "present_evidence", "examine_evidence"])
    body = {
        "callId": "call-1", "roomEpoch": "epoch-1", "stepId": "step-1",
        "stepRunId": "run-1", "sourceStateVersion": 10,
        "caseRevisionId": "revision-1",
        "caseContentSha256": "a" * 64,
        "procedureRevisionId": "procedure-1",
        "procedureSha256": "b" * 64,
        "courtTypeId": "criminal" if criminal else "civil",
        "targetParticipantId": "judge-1",
        "investigationId": "interaction-1", "decisionRevision": 3,
        "scope": scope,
        "interaction": {
            "investigationId": "interaction-1", "mode": mode,
            "status": "ready", "decisionRevision": 3,
            "currentTopicId": "topic-1",
            "displayedEvidenceGroupIds": [],
            "presentedEvidenceGroupIds": [],
            "pendingRequests": ([{"requestId": "request-1",
                                  "participantId": "person-1",
                                  "speechKind": kinds[0], "topicId": "topic-1",
                                  "reason": "请允许我就本事项发言。",
                                  "locked": False}]
                                if pending else []),
            "allowedSpeakerRoles": [first_role, second_role],
            "speechKinds": kinds, "roundIndex": 1 if mode == "criminal_debate" else 0,
            "roundLabels": ["第一轮", "第二轮"] if mode == "criminal_debate" else [],
            "activeTurn": None,
        },
        "speechRecords": [],
    }
    case = json.loads((Path(__file__).parent / "fixtures/unified_trial" / ("criminal-criminal_investigation-judge.json" if criminal else "civil-civil_investigation-judge.json")).read_text(encoding="utf-8"))["caseContent"]
    ids = {next(p["participantId"] for p in case["participants"] if p["role"] == role): new for role, new in (("judge", "judge-1"), (first_role, "person-1"), (second_role, "person-2"))}
    ids[case["disputeFocuses"][0]["focusId"]] = "topic-1"
    def replace(value):
        if isinstance(value, dict): return {k: replace(v) for k,v in value.items()}
        if isinstance(value, list): return [replace(v) for v in value]
        return ids.get(value,value) if isinstance(value,str) else value
    body["caseContent"] = replace(case)

    if scope == "request":
        body["requestId"] = "request-1"
    return JudgeDecisionRequest.model_validate(body)


def action(kind, **fields):
    return json.dumps({"decision": "action", "action": {"type": kind, **fields},
                       "utterance": {"mode": "text", "text": "请继续。"}},
                      ensure_ascii=False)


@pytest.mark.parametrize("mode", [
    "civil_investigation", "criminal_investigation", "criminal_debate",
])
def test_all_domains_support_the_same_three_consultation_scopes(mode):
    selected = request(mode)
    result = bind_judge_decision(action("grant_request", requestId="request-1"),
                                 selected)
    assert result.scope == "request" and result.action.requestId == "request-1"

    next_request = request(mode, "next", pending=False)
    result = bind_judge_decision(action("invite_participant",
                                        participantId="person-1",
                                        speechKind=next_request.interaction.speechKinds[0],
                                        topicId="topic-1"), next_request)
    assert result.action.participantId == "person-1"

    summary = request(mode, "summary", pending=False)
    result = bind_judge_decision(action("close_investigation"), summary)
    assert result.action.type == "close_investigation"
    assert result.investigationId == summary.investigationId


@pytest.mark.parametrize("mode", [
    "civil_investigation", "criminal_investigation", "criminal_debate",
])
def test_scope_cannot_change_the_requested_work_page(mode):
    selected = request(mode)
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(action("invite_participant", participantId="person-1",
                                   speechKind=selected.interaction.speechKinds[0],
                                   topicId="topic-1"), selected)
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(action("grant_request", requestId="request-1"),
                            request(mode, "next"))
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(action("close_investigation"),
                            request(mode, "next"))


def test_request_is_bound_to_current_pending_requests():
    with pytest.raises(ValidationError):
        request("criminal_investigation", "request", pending=False)
    selected = request("criminal_debate")
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(action("reject_request", requestId="another"), selected)


@pytest.mark.parametrize("mode", [
    "civil_investigation", "criminal_investigation", "criminal_debate",
])
@pytest.mark.parametrize("status", ["ready", "awaiting_speech", "presenting"])
def test_summary_draft_allows_pending_requests_and_an_occupied_floor(mode, status):
    body = request(mode, "summary", pending=True).model_dump(exclude_unset=True)
    state = body["interaction"]
    state["status"] = status
    if status != "ready":
        state["activeTurn"] = {
            "turnId": "ongoing-turn", "speakerId": "person-1", "kind": "participant",
            "speechKind": state["speechKinds"][0], "topicId": "topic-1",
            "plannedAction": None, "sourceRequestId": None,
        }
    selected = JudgeDecisionRequest.model_validate(body)
    result = bind_judge_decision(action("close_investigation"), selected)
    assert result.action.type == "close_investigation"
    assert len(selected.interaction.pendingRequests) == 1
    assert model_input(selected)["interaction"]["activeTurn"] == state["activeTurn"]
    if status != "ready":
        body["scope"] = "next"
        with pytest.raises(ValidationError):
            JudgeDecisionRequest.model_validate(body)


def test_automatic_judge_still_cannot_drop_pending_requests():
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(action("close_investigation"),
                            request("civil_investigation", "auto", pending=True))


def test_shared_summary_prompt_allows_busy_manual_closure():
    seed = Path(__file__).parents[1] / "infra/db/seed/agent.json"
    agents = json.loads(seed.read_text(encoding="utf-8"))
    prompts = [agent["system_prompt"] for agent in agents if agent["name"] in {
        "virtual_court_civil_investigation_judge", "virtual_court_criminal_judge",
    }]
    assert len(prompts) == 2 and prompts[0] == prompts[1]
    for prompt in prompts:
        assert "即使有待处理申请或正在发言" in prompt
        assert "草稿不直接执行动作" in prompt


def test_invite_checks_role_speech_kind_and_topic():
    selected = request("criminal_debate", "next", pending=False)
    for fields in (
        {"participantId": "person-3", "speechKind": "debate_statement",
         "topicId": "topic-1"},
        {"participantId": "person-1", "speechKind": "statement",
         "topicId": "topic-1"},
        {"participantId": "person-1", "speechKind": "debate_statement",
         "topicId": "unknown"},
    ):
        with pytest.raises(InvestigationInvalidResponseError):
            bind_judge_decision(action("invite_participant", **fields), selected)


def test_auto_round_is_exclusive_to_debate_and_never_skips_requests():
    assert bind_judge_decision(action("next_round"),
                               request("criminal_debate", "auto", pending=False)
                               ).action.type == "next_round"
    for selected in (request("criminal_debate", "auto", pending=True),
                     request("criminal_investigation", "auto", pending=False)):
        with pytest.raises(InvestigationInvalidResponseError):
            bind_judge_decision(action("next_round"), selected)


def test_model_cannot_supply_bindings_and_response_must_match_request():
    selected = request("criminal_investigation", "summary", pending=False)
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(json.dumps({"decision": "handoff", "reason": "需人工处理",
                                        "scope": "request"}), selected)
    response = bind_judge_decision(json.dumps({"decision": "handoff",
                                               "reason": "需人工处理"}), selected)
    changed = response.model_copy(update={"decisionRevision": 4})
    with pytest.raises(InvestigationInvalidResponseError):
        validate_judge_decision(changed, selected)


def test_defer_and_nonempty_summary_utterance():
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(json.dumps({"decision": "defer", "reason": "稍后处理"}),
                            request("civil_investigation", "summary", pending=False))
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(json.dumps({"decision": "action",
                                        "action": {"type": "close_investigation"},
                                        "utterance": {"mode": "text", "text": " "}}),
                            request("criminal_debate", "summary", pending=False))


def test_request_rejects_wrong_domain_or_unordered_records():
    body = request("criminal_investigation", "next", pending=False).model_dump(
        exclude_unset=True)
    body["courtTypeId"] = "civil"
    with pytest.raises(ValidationError):
        JudgeDecisionRequest.model_validate(body)


def test_request_validates_application_details_and_record_references():
    body = request("civil_investigation").model_dump(exclude_unset=True)
    body["interaction"]["pendingRequests"][0]["topicId"] = "unknown"
    with pytest.raises(ValidationError):
        JudgeDecisionRequest.model_validate(body)
    body["interaction"]["pendingRequests"][0]["topicId"] = "topic-1"
    body["speechRecords"] = [{
        "sequence": 1, "stepId": "step-1", "participantId": "person-1",
        "roleId": "defendant", "text": "事实陈述。", "turnId": "turn-1",
        "speechKind": "statement", "topicId": "topic-1",
        "evidenceGroupIds": [], "contextEvidenceGroupIds": [],
    }]
    with pytest.raises(ValidationError):
        JudgeDecisionRequest.model_validate(body)
    body["courtTypeId"] = "criminal"
    record = {
        "stepId": "step-1", "participantId": "person-1",
        "roleId": "prosecutor", "text": "事实陈述。", "turnId": "turn-1",
        "speechKind": "statement", "topicId": "topic-1",
        "evidenceGroupIds": [], "contextEvidenceGroupIds": [],
    }
    body["speechRecords"] = [record | {"sequence": 2}, record | {"sequence": 1}]
    with pytest.raises(ValidationError):
        JudgeDecisionRequest.model_validate(body)


def test_response_rejects_duplicate_json_fields_and_unknown_actions():
    selected = request("criminal_investigation", "next", pending=False)
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision('{"decision":"handoff","decision":"action",'
                            '"reason":"人工处理"}', selected)
    with pytest.raises(InvestigationInvalidResponseError):
        bind_judge_decision(action("set_context"), selected)


@pytest.mark.anyio
@pytest.mark.parametrize("mode", [
    "civil_investigation", "criminal_investigation", "criminal_debate",
])
async def test_shared_service_uses_domain_agent_and_binds_model_output(mode):
    selected = request(mode, "summary", pending=False)

    class Runner:
        async def execute(self, **kwargs):
            projected = json.loads(kwargs["query"])
            assert projected == model_input(selected)
            assert "callId" not in projected and "roomEpoch" not in projected
            assert "investigationId" not in projected["interaction"]
            assert "decisionRevision" not in projected["interaction"]
            return AgentExecution(action("close_investigation"))

    class Factory:
        async def get_runner_by_name(self, name):
            assert name == ("virtual_court_criminal_judge" if
                            mode.startswith("criminal_") else
                            "virtual_court_civil_investigation_judge")
            return Runner()

    result = await InteractionJudgeService(Factory()).decide(selected)
    assert result.callId == selected.callId
    assert result.scope == "summary"
    assert result.action.type == "close_investigation"


def test_only_new_domain_routes_are_exposed_and_route_domain_is_checked(monkeypatch):
    monkeypatch.setattr(settings, "virtual_court_internal_service_token",
                        SecretStr("test-only"))

    class Service:
        async def decide(self, body):
            return bind_judge_decision(action("close_investigation"), body)

    from types import SimpleNamespace
    app = FastAPI()
    app.state.container = SimpleNamespace(interaction_judge_service=Service())
    app.include_router(router, prefix="/api/v3/integrations/virtual-court")
    app.include_router(investigation_router,
                       prefix="/api/v3/integrations/virtual-court")
    client = TestClient(app)
    prefix = "/api/v3/integrations/virtual-court"
    headers = {"Authorization": "Bearer test-only"}
    for domain, mode in (("civil", "civil_investigation"),
                         ("criminal", "criminal_debate")):
        body = request(mode, "summary", pending=False).model_dump(exclude_unset=True)
        response = client.post(prefix + f"/{domain}/interaction/judge/decision",
                               headers=headers, json=body)
        assert response.status_code == 200, response.text
        assert response.json()["scope"] == "summary"
        other = "criminal" if domain == "civil" else "civil"
        response = client.post(prefix + f"/{other}/interaction/judge/decision",
                               headers=headers, json=body)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert client.post(prefix + "/civil/investigation/judge/next-action",
                       headers=headers, json={}).status_code == 404
    assert client.post(prefix + "/investigation/judge/next-action",
                       headers=headers, json={}).status_code == 404
    assert client.post(prefix + "/investigation/participant/intent",
                       headers=headers, json={}).status_code == 404
    assert client.post(prefix + "/investigation/participant/speech",
                       headers=headers, json={}).status_code == 404


@pytest.mark.anyio
async def test_repair_restates_the_current_scope_instead_of_only_field_name():
    selected = request("criminal_debate", "next", pending=False)

    class Runner:
        calls = 0

        async def execute(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return AgentExecution(action("close_investigation"))
            assert "scope=next" in kwargs["query"]
            assert "允许的动作：invite_participant" in kwargs["query"]
            return AgentExecution(json.dumps({"decision":"handoff", "reason":"请法官指定下一位发言人。"}, ensure_ascii=False))

    runner = Runner()

    class Factory:
        async def get_runner_by_name(self, name):
            return runner

    result = await InteractionJudgeService(Factory()).decide(selected)
    assert result.decision == "handoff" and runner.calls == 2
