"""Validate one shared participant HTTP shape and reuse domain agents."""

from fastapi import HTTPException

from app.schemas.integrations.virtual_court.criminal_interaction import CriminalInteractionRequest
from app.schemas.integrations.virtual_court.investigation import (
    ParticipantIntentRequest, ParticipantSpeechRequest,
)
from app.schemas.integrations.virtual_court.participant_interaction import (
    ParticipantInteractionRequest, ParticipantInteractionResponse,
)


def _invalid(message: str):
    raise HTTPException(status_code=422, detail=message)


def civil_request(body: ParticipantInteractionRequest, *, speech: bool):
    if (body.targetRoleId not in {"plaintiff", "defendant"} or
            body.speechPurpose != ("turn" if speech else None) or
            (body.turnId is None) != (not speech) or
            any(getattr(body, field) is not None for field in (
                "caseRevisionId", "caseContentSha256",
                "procedureVersionId", "procedureSha256"))):
        _invalid("invalid civil participant request")
    state = body.interaction
    required_state = (
        "investigationId", "status", "decisionRevision", "currentTopicId",
        "displayedEvidenceGroupIds", "pendingRequests", "activeTurn",
    )
    if any(key not in state for key in required_state):
        _invalid("incomplete civil interaction")
    turn = state["activeTurn"]
    if isinstance(turn, dict):
        turn = {key: value for key, value in turn.items()
                if key != "requiresEvidenceGroupIds"}
    records = []
    for record in body.records:
        if "participantId" not in record or "speakerId" in record:
            _invalid("records must use participantId")
        records.append({**record, "speakerId": record["participantId"]})
        del records[-1]["participantId"]
    data = {
        "investigation_id": body.investigationId,
        "case_context": body.caseContext,
        "investigation": {**{key: state[key] for key in required_state},
                          "activeTurn": turn},
        "records": records,
        "participant_id": body.targetParticipantId,
        **({"turn_id": body.turnId} if speech else
           {"decision_revision": body.decisionRevision}),
    }
    try:
        return (ParticipantSpeechRequest if speech else
                ParticipantIntentRequest).model_validate(data)
    except (KeyError, ValueError) as exc:
        _invalid(str(exc))


def criminal_request(body: ParticipantInteractionRequest, operation: str):
    if (operation == "intent" and
            (body.turnId is not None or body.speechPurpose is not None) or
            operation != "intent" and
            (body.turnId is None or body.speechPurpose !=
             ("investigation_summary" if operation == "summary_speech" else "turn"))):
        _invalid("invalid criminal participant operation")
    data = body.model_dump(mode="json", exclude_none=True)
    for field in ("investigationId", "decisionRevision", "turnId", "speechPurpose"):
        data.pop(field, None)
    data["casePackage"] = data.pop("caseContext")
    data["contractVersion"] = "criminal-ai-v1"
    data["operation"] = operation
    try:
        return CriminalInteractionRequest.model_validate(data)
    except ValueError as exc:
        _invalid(str(exc))


def response(body: ParticipantInteractionRequest, result: dict) -> ParticipantInteractionResponse:
    return ParticipantInteractionResponse(
        callId=body.callId, roomEpoch=body.roomEpoch,
        stepRunId=body.stepRunId,
        sourceStateVersion=body.sourceStateVersion,
        investigationId=body.investigationId,
        decisionRevision=body.decisionRevision,
        turnId=body.turnId, result=result,
    )
