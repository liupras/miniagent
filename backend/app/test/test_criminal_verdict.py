"""The verdict Agent may cite only the frozen courtroom basis."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.runtime.agent.execution import AgentExecution
from app.schemas.integrations.virtual_court.criminal_verdict import CriminalVerdictRequest
from app.services.virtual_court.criminal_verdict_service import (
    AGENT, CriminalVerdictService, model_result,
)
from app.services.virtual_court.exceptions import (
    InvestigationInvalidResponseError, InvestigationTimeoutError,
)


FIXTURE = Path(__file__).parent / "fixtures" / "criminal-ai-v1-request.json"
SEED = Path(__file__).parents[1] / "infra" / "db" / "seed" / "agent.json"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def request_body():
    body = json.loads((FIXTURE.parent / "unified_trial/criminal-verdict.json").read_text(encoding="utf-8"))
    for record in body["basis"]["speechRecords"]:
        record.update(evidenceGroupIds=[], contextEvidenceGroupIds=[])
    return body



def decision(body):
    basis = body["basis"]
    law_id = basis["caseContent"]["legalSources"][0]["legalSourceId"]
    return {"status": "decision", "decision": {
        "findings": [{"focusId": item["focusId"],
                      "conclusion": "现有庭审材料不足以确认该事项。",
                      "supportRefs": ["speech:1"], "contraryRefs": []}
                     for item in basis["caseContent"]["disputeFocuses"]],
        "chargeDecisions": [{"chargeId": item["chargeId"],
                             "outcome": "acquitted",
                             "reason": "现有材料不足以认定。",
                             "dispositionText": "",
                             "legalSourceIds": [law_id],
                             "basisRefs": ["speech:1", f"legal:{law_id}"]}
                            for item in basis["caseContent"]["criminal"]["charges"]],
    }}


class Runner:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.calls = []

    async def execute(self, **kwargs):
        self.calls.append(kwargs)
        return AgentExecution(next(self.outputs))


class Factory:
    def __init__(self, runner):
        self.runner = runner
        self.names = []

    async def get_runner_by_name(self, name):
        self.names.append(name)
        return self.runner


@pytest.mark.anyio
async def test_verdict_uses_one_dedicated_agent_and_echoes_bindings():
    body = request_body()
    runner = Runner([json.dumps(decision(body), ensure_ascii=False)])
    factory = Factory(runner)
    response = await CriminalVerdictService(factory).run(
        CriminalVerdictRequest.model_validate(body))
    assert factory.names == [AGENT]
    assert response.decisionRunId == body["decisionRunId"]
    assert response.basisSha256 == body["basisSha256"]
    assert json.loads(runner.calls[0]["query"]) == {"basis": body["basis"]}
    assert "roomEpoch" not in runner.calls[0]["query"]


@pytest.mark.anyio
async def test_case_material_can_be_cited_without_structured_speech_links():
    body = request_body()
    output = decision(body)
    material = body["basis"]["caseContent"]["evidenceGroups"][0]["materials"][0]
    output["decision"]["findings"][0]["supportRefs"] = ["evidence:" + material["materialId"]]
    runner = Runner([json.dumps(output, ensure_ascii=False)])
    response = await CriminalVerdictService(Factory(runner)).run(
        CriminalVerdictRequest.model_validate(body))
    assert response.status == "decision"
    assert len(runner.calls) == 1
    assert "evidenceUsage" not in json.loads(runner.calls[0]["query"])["basis"]


@pytest.mark.anyio
async def test_unknown_material_is_rejected_after_retry():
    body = request_body()
    output = decision(body)
    output["decision"]["findings"][0]["supportRefs"] = ["evidence:unknown-material"]
    raw = json.dumps(output, ensure_ascii=False)
    runner = Runner([raw, raw])
    with pytest.raises(InvestigationInvalidResponseError):
        await CriminalVerdictService(Factory(runner)).run(
            CriminalVerdictRequest.model_validate(body))
    assert len(runner.calls) == 2


@pytest.mark.anyio
async def test_handoff_is_explicit():
    body = request_body()
    runner = Runner(['{"status":"handoff","handoffReason":"材料不足。"}'])
    response = await CriminalVerdictService(Factory(runner)).run(
        CriminalVerdictRequest.model_validate(body))
    assert response.status == "handoff" and response.decision is None


def test_verdict_text_limits_match_court_parser():
    request = CriminalVerdictRequest.model_validate(request_body())
    handoff = {"status": "handoff", "handoffReason": "😀" * 8000}
    assert model_result(json.dumps(handoff, ensure_ascii=False), request) == handoff
    handoff["handoffReason"] += "😀"
    with pytest.raises(InvestigationInvalidResponseError):
        model_result(json.dumps(handoff, ensure_ascii=False), request)

    output = decision(request_body())
    assert model_result(json.dumps(output, ensure_ascii=False), request) == output
    output["decision"]["pronouncementText"] = "刑事判决书（教学模拟）"
    with pytest.raises(InvestigationInvalidResponseError):
        model_result(json.dumps(output, ensure_ascii=False), request)


def test_final_statement_must_be_in_frozen_basis():
    body = request_body()
    body["basis"]["speechRecords"][-1]["stepId"] = "最后陈述 / 被告人陈述"
    assert CriminalVerdictRequest.model_validate(body).basis["speechRecords"][-1]["stepId"] == "最后陈述 / 被告人陈述"
    body["basis"]["speechRecords"][-1]["role"] = "prosecutor"
    with pytest.raises(ValidationError):
        CriminalVerdictRequest.model_validate(body)


def test_verdict_agent_seeded():
    prompts = {row["name"]: row["system_prompt"] for row in
               json.loads(SEED.read_text(encoding="utf-8"))}
    assert "不构成拒绝生成判决的理由" in prompts[AGENT]
    assert "各方主张" in prompts[AGENT] and "实际讨论" in prompts[AGENT]
    assert "evidenceUsage" not in prompts[AGENT]
    assert "不输出 pronouncementText" in prompts[AGENT]
    assert "含模拟训练说明" not in prompts[AGENT]


def test_verdict_agent_seed_refreshes_prompt():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.infra.db.database import Agent, Base, LLM
    from app.infra.db.initializer import DatabaseManager

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            db.add(LLM(name="bailian_qwen_plus", provider_name="test",
                       base_url="http://localhost", model_name="test"))
            db.flush()
            manager = object.__new__(DatabaseManager)
            manager._seed_agent(db, force=False)
            db.flush()
            agent = db.query(Agent).filter_by(name=AGENT).one()
            assert agent.is_active and agent.llm_id
            agent.system_prompt = "stale"
            db.flush()
            manager._seed_agent(db, force=False)
            db.flush()
            assert "不构成拒绝生成判决的理由" in agent.system_prompt
    finally:
        engine.dispose()


@pytest.mark.anyio
async def test_invalid_citation_retry_identifies_the_exact_field():
    body = request_body()
    bad = decision(body)
    bad["decision"]["findings"][0]["supportRefs"] = ["speech:<1>"]
    runner = Runner([json.dumps(bad), json.dumps(decision(body))])
    response = await CriminalVerdictService(Factory(runner)).run(
        CriminalVerdictRequest.model_validate(body))
    assert response.status == "decision"
    assert "$.decision.findings[0].supportRefs[0]" in runner.calls[1]["query"]


@pytest.mark.anyio
async def test_findings_reference_is_repaired_with_value_and_rule():
    body = request_body()
    bad = decision(body)
    bad["decision"]["chargeDecisions"][0]["basisRefs"] = ["findings:0"]
    runner = Runner([json.dumps(bad), json.dumps(decision(body))])
    response = await CriminalVerdictService(Factory(runner)).run(
        CriminalVerdictRequest.model_validate(body))
    assert response.status == "decision"
    correction = runner.calls[1]["query"]
    assert "$.decision.chargeDecisions[0].basisRefs[0]" in correction
    assert '"value": "findings:0"' in correction
    assert "does not match" in correction
    assert "evidence:materialId、speech:sequence、legal:legalSourceId" in correction
    assert "返回完整结果" in correction


@pytest.mark.anyio
async def test_correction_timeout_is_reported_without_more_retries():
    body = request_body()
    bad = decision(body)
    bad["decision"]["chargeDecisions"][0]["basisRefs"] = ["findings:0"]

    class BlockingCorrectionRunner(Runner):
        async def execute(self, **kwargs):
            if not self.calls:
                return await super().execute(**kwargs)
            self.calls.append(kwargs)
            await asyncio.Event().wait()

    runner = BlockingCorrectionRunner([json.dumps(bad)])
    with pytest.raises(InvestigationTimeoutError):
        await CriminalVerdictService(Factory(runner), timeout_seconds=0.1).run(
            CriminalVerdictRequest.model_validate(body))
    assert len(runner.calls) == 2
