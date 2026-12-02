"""Run the shared civil and criminal judge decision prompt."""

import asyncio
import json

from app.runtime.agent.agent_factory import AgentInactiveError, AgentNotFoundError
from app.runtime.agent.exceptions import ToolNotRegisteredError
from app.runtime.agent.tool_builder import ToolBuildError
from app.runtime.llm.exceptions import ContextBudgetExceeded
from app.runtime.llm.models import LLMClientError
from app.schemas.integrations.virtual_court.interaction_judge import (
    JudgeDecisionRequest, JudgeDecisionResponse,
)

from .exceptions import (
    InvestigationConfigurationError, InvestigationContextError,
    InvestigationInvalidResponseError, InvestigationTimeoutError,
    InvestigationUnavailableError,
)
from .interaction_judge_validator import SCOPE_ACTIONS, bind_judge_decision


AGENTS = {
    "civil": "virtual_court_civil_investigation_judge",
    "criminal": "virtual_court_criminal_judge",
}


def model_input(request: JudgeDecisionRequest) -> dict:
    """Give the model business context, never authoritative response bindings."""
    return {
        "scope": request.scope,
        **({"requestId": request.requestId} if request.scope == "request" else {}),
        "caseContent": request.caseContent,
        "interaction": request.interaction.model_dump(
            mode="json", exclude={"investigationId", "decisionRevision"}),
        "speechRecords": [record.model_dump(mode="json") for record in request.speechRecords],
    }


class InteractionJudgeService:
    def __init__(self, agent_factory, *, timeout_seconds=120.0):
        self._agent_factory = agent_factory
        self._timeout_seconds = timeout_seconds

    async def decide(self, request: JudgeDecisionRequest) -> JudgeDecisionResponse:
        business_query = json.dumps(model_input(request), ensure_ascii=False)
        try:
            async with asyncio.timeout(self._timeout_seconds):
                runner = await self._agent_factory.get_runner_by_name(
                    AGENTS[request.courtTypeId])
                query = business_query
                history = None
                for attempt in range(2):
                    execution = None
                    try:
                        execution = await runner.execute(
                            query=query, history=history, preserve_context=True)
                        if execution.stop_reason != "completed" or execution.tools:
                            raise InvestigationInvalidResponseError(params={
                                "reason": "unexpected_agent_execution", "field": "response"})
                        return bind_judge_decision(execution.text, request)
                    except ToolNotRegisteredError as exc:
                        invalid = InvestigationInvalidResponseError(params={
                            "reason": "unexpected_tool_call", "field": "response"},
                            cause=exc)
                    except InvestigationInvalidResponseError as exc:
                        invalid = exc
                    if attempt:
                        raise invalid
                    history = [
                        {"role": "user", "content": business_query},
                        {"role": "assistant",
                         "content": execution.text if execution else ""},
                    ]
                    query = ("上次输出未通过校验。请仅依据原始输入修正 JSON；错误字段："
                             + str(invalid.params.get("field", "response"))
                             + f"。当前 scope={request.scope}，允许的动作："
                             + "、".join(sorted(SCOPE_ACTIONS[request.scope]))
                             + "；无法执行时返回 handoff，不得扩大操作范围。")
        except TimeoutError as exc:
            raise InvestigationTimeoutError(
                params={"timeout": self._timeout_seconds}, cause=exc) from exc
        except ContextBudgetExceeded as exc:
            raise InvestigationContextError(
                params={"reason": "model_context_budget", "field": "records"},
                cause=exc) from exc
        except (ToolBuildError, AgentNotFoundError, AgentInactiveError) as exc:
            raise InvestigationConfigurationError(
                params={"reason": "agent_configuration"}, cause=exc) from exc
        except LLMClientError as exc:
            raise InvestigationUnavailableError(cause=exc) from exc
