"""Validate one judge choice against its requested civil or criminal work page."""

from pydantic import ValidationError

from app.schemas.integrations.strict_json import strict_json
from app.schemas.integrations.virtual_court.interaction_judge import (
    JudgeDecisionRequest, JudgeDecisionResponse,
)

from app.schemas.integrations.virtual_court.runtime_case import topic_ids
from .exceptions import InvestigationInvalidResponseError


MAX_RESPONSE_BYTES = 131_072

SCOPE_ACTIONS = {
    "request": {"grant_request", "reject_request"},
    "next": {"invite_participant"},
    "summary": {"close_investigation"},
    "auto": {"grant_request", "reject_request", "invite_participant",
             "close_investigation", "next_round"},
}


def _invalid(field: str, cause: Exception | None = None):
    raise InvestigationInvalidResponseError(
        params={"reason": "schema_validation_failed", "field": field}, cause=cause)


def validate_judge_decision(response: JudgeDecisionResponse,
                            request: JudgeDecisionRequest) -> JudgeDecisionResponse:
    for field in ("callId", "roomEpoch", "stepRunId", "sourceStateVersion",
                  "investigationId", "decisionRevision", "scope"):
        if getattr(response, field) != getattr(request, field):
            _invalid(field)
    if response.decision == "defer" and request.scope != "request":
        _invalid("decision")
    if response.decision != "action":
        return response

    action = response.action
    if action.type not in SCOPE_ACTIONS[request.scope]:
        _invalid("action.type")
    state = request.interaction
    if action.type in {"grant_request", "reject_request"}:
        if (request.scope == "request" and action.requestId != request.requestId or
                not any(item.requestId == action.requestId and not item.locked
                        for item in state.pendingRequests)):
            _invalid("action.requestId")
    elif action.type == "invite_participant":
        people = {p["participantId"]: p["role"] for p in request.caseContent["participants"]}
        role = people.get(action.participantId)
        topics = topic_ids(request.caseContent)
        if (role not in state.allowedSpeakerRoles or
                action.speechKind not in state.speechKinds or
                action.topicId not in topics or
                role == "witness" and action.speechKind != "statement"):
            _invalid("action.invite_participant")
    elif action.type == "close_investigation":
        if state.pendingRequests and request.scope != "summary":
            _invalid("action.type")
    elif action.type == "next_round":
        if (state.mode != "criminal_debate" or state.pendingRequests or
                state.roundIndex >= len(state.roundLabels)):
            _invalid("action.type")
    return response


def bind_judge_decision(raw: str,
                        request: JudgeDecisionRequest) -> JudgeDecisionResponse:
    """Model supplies only a decision; MiniAgent restores authoritative bindings."""
    try:
        result = strict_json(raw, max_bytes=MAX_RESPONSE_BYTES)
        if not isinstance(result, dict):
            _invalid("response")
        decision = result.get("decision")
        if decision not in {"action", "defer", "handoff"}:
            _invalid("decision")
        expected = ({"decision", "action", "utterance"} if decision == "action"
                    else {"decision", "reason"})
        if set(result) != expected:
            _invalid("response")
        response = JudgeDecisionResponse.model_validate({
            "callId": request.callId,
            "roomEpoch": request.roomEpoch,
            "stepRunId": request.stepRunId,
            "sourceStateVersion": request.sourceStateVersion,
            "investigationId": request.investigationId,
            "decisionRevision": request.decisionRevision,
            "scope": request.scope,
            **result,
        })
        if len(response.model_dump_json(exclude_unset=True).encode("utf-8")) > MAX_RESPONSE_BYTES:
            _invalid("response_size")
        return validate_judge_decision(response, request)
    except (ValidationError, ValueError, TypeError, UnicodeError, RecursionError) as error:
        field = "response"
        if isinstance(error, ValidationError):
            field = ".".join(map(str, error.errors()[0]["loc"])) or field
        _invalid(field, error)
