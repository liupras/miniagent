"""Civil participant agents receive business context without room bindings."""

import json
from pathlib import Path

import pytest

from app.runtime.agent.execution import AgentExecution
from app.schemas.integrations.virtual_court.investigation import (
    ParticipantIntentRequest, ParticipantSpeechRequest,
)
from app.services.virtual_court.investigation_model_input import (
    build_intent_model_input, build_speech_model_input,
)
from app.services.virtual_court.investigation_service import InvestigationAgentService


EXAMPLES = Path(__file__).parent / "fixtures" / "investigation-v4.examples.json"
SEED = Path(__file__).parents[1] / "infra" / "db" / "seed" / "agent.json"


@pytest.fixture
def anyio_backend():
    return "asyncio"


class Runner:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    async def execute(self, **kwargs):
        self.calls.append(kwargs)
        return AgentExecution(json.dumps(self.answer, ensure_ascii=False))


class Factory:
    def __init__(self, runner):
        self.runner = runner
        self.names = []

    async def get_runner_by_name(self, name):
        self.names.append(name)
        return self.runner


@pytest.mark.anyio
@pytest.mark.parametrize("operation,fixture_name,request_type,projector,answer", [
    ("intent", "participantIntentRequest", ParticipantIntentRequest,
     build_intent_model_input, {"decision": "pass"}),
    ("speech", "participantSpeechRequest", ParticipantSpeechRequest,
     build_speech_model_input, {"speech": "我方就授权来源作补充说明。"}),
])
async def test_participant_service_projects_and_binds_response(
        operation, fixture_name, request_type, projector, answer):
    data = json.loads(EXAMPLES.read_text(encoding="utf-8"))[fixture_name]
    request = request_type.model_validate(data)
    runner = Runner(answer)
    factory = Factory(runner)
    service = InvestigationAgentService(factory)
    result = await getattr(service, operation)(request)
    assert factory.names == [service.AGENTS[operation][0]]
    assert len(runner.calls) == 1
    assert json.loads(runner.calls[0]["query"]) == projector(request)
    assert all(field not in runner.calls[0]["query"] for field in
               ('"investigation_id"', '"decision_revision"', '"turn_id"'))
    assert result.investigation_id == request.investigation_id
    if operation == "speech":
        assert result.turn_id == request.turn_id
    else:
        assert result.decision_revision == request.decision_revision


def test_civil_participant_service_has_no_judge_operation():
    assert set(InvestigationAgentService.AGENTS) == {"intent", "speech"}
    assert not hasattr(InvestigationAgentService, "next_action")
    prompts = {row["name"]: row["system_prompt"] for row in
               json.loads(SEED.read_text(encoding="utf-8"))}
    assert prompts["virtual_court_civil_investigation_judge"] == prompts[
        "virtual_court_criminal_judge"]
