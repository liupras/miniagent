"""Shared civil and criminal judge decision contract.

The route selects the court domain. The request names the current interaction
and the requested decision scope; model output never supplies room bindings.
"""

from typing import Annotated, Any, Literal, Union

from pydantic import Field, model_validator

from .judge import StrictModel
from .runtime_case import SpeechRecord, validate_case, validate_records, topic_ids


Id = Annotated[str, Field(min_length=1, max_length=128, pattern=r"\S")]
Sha256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Mode = Literal["civil_investigation", "criminal_investigation", "criminal_debate"]
Scope = Literal["auto", "request", "next", "summary"]


class JudgeFloorRequest(StrictModel):
    requestId: Id
    participantId: Id
    speechKind: Id
    topicId: Id | None
    reason: Annotated[str, Field(max_length=500)]
    locked: bool


class JudgeInteraction(StrictModel):
    investigationId: Id
    mode: Mode
    status: Literal["ready", "awaiting_speech", "presenting"]
    decisionRevision: Annotated[int, Field(ge=0)]
    currentTopicId: Id | None
    displayedEvidenceGroupIds: list[Id]
    presentedEvidenceGroupIds: list[Id]
    pendingRequests: list[JudgeFloorRequest] = Field(max_length=100)
    allowedSpeakerRoles: list[Id]
    speechKinds: list[Id]
    roundIndex: Annotated[int, Field(ge=0)]
    roundLabels: list[str] = Field(max_length=20)
    activeTurn: "JudgeActiveTurn | None"


class JudgeDecisionRequest(StrictModel):
    callId: Id
    roomEpoch: Id
    stepId: Id
    stepRunId: Id
    sourceStateVersion: Annotated[int, Field(ge=0)]
    caseRevisionId: Id
    caseContentSha256: Sha256
    procedureRevisionId: Id
    procedureSha256: Sha256
    courtTypeId: Literal["civil", "criminal"]
    targetParticipantId: Id
    investigationId: Id
    decisionRevision: Annotated[int, Field(ge=0)]
    scope: Scope
    requestId: Id | None = None
    interaction: JudgeInteraction
    caseContent: dict[str, Any]
    speechRecords: list[SpeechRecord] = Field(max_length=512)

    @model_validator(mode="after")
    def current_decision(self):
        state = self.interaction
        if (state.status == "ready") != (state.activeTurn is None):
            raise ValueError("interaction status and activeTurn disagree")
        if self.scope != "summary" and state.status != "ready":
            raise ValueError("scheduling requires an idle interaction")
        if state.activeTurn is not None and state.activeTurn.kind == "summary":
            raise ValueError("interaction is already closing")
        if (self.investigationId != state.investigationId or
                self.decisionRevision != state.decisionRevision):
            raise ValueError("decision binding does not match interaction")
        if state.mode.startswith("civil_") != (self.courtTypeId == "civil"):
            raise ValueError("court domain does not match interaction mode")
        validate_case(self.caseContent, self.courtTypeId)
        validate_records(self.speechRecords, self.caseContent["participants"])
        people = self.caseContent["participants"]
        person_ids = [p["participantId"] for p in people]
        topics = topic_ids(self.caseContent)
        request_ids = [r.requestId for r in state.pendingRequests]
        if len(set(request_ids)) != len(request_ids):
            raise ValueError("duplicate requestId")
        if not any(p["participantId"] == self.targetParticipantId and p["role"] == "judge" for p in people):
            raise ValueError("target participant is not judge")
        if (len(state.allowedSpeakerRoles) != len(set(state.allowedSpeakerRoles)) or
                len(state.speechKinds) != len(set(state.speechKinds)) or
                not state.allowedSpeakerRoles or not state.speechKinds):
            raise ValueError("invalid step speech configuration")
        if (state.currentTopicId is not None and
                state.currentTopicId not in topics):
            raise ValueError("current topic is not in the case")
        if (len(state.displayedEvidenceGroupIds) !=
                len(set(state.displayedEvidenceGroupIds)) or
                len(state.presentedEvidenceGroupIds) !=
                len(set(state.presentedEvidenceGroupIds))):
            raise ValueError("duplicate evidence reference")
        if any(item.participantId not in person_ids or
               item.speechKind not in state.speechKinds or
               item.topicId is not None and item.topicId not in topics
               for item in state.pendingRequests):
            raise ValueError("invalid pending request reference")
        if self.scope == "request":
            if not any(item.requestId == self.requestId and not item.locked
                       for item in state.pendingRequests):
                raise ValueError("selected request is not pending and unlocked")
        elif "requestId" in self.model_fields_set:
            raise ValueError("requestId is only valid for request scope")
        turn = state.activeTurn
        if turn is not None:
            if turn.kind == "participant":
                if (turn.speakerId not in person_ids or
                        turn.speechKind not in state.speechKinds or
                        turn.topicId not in topics or turn.plannedAction is not None):
                    raise ValueError("invalid active participant turn")
            elif turn.speakerId != "judge" or turn.plannedAction is None:
                raise ValueError("invalid active judge turn")
        return self


class GrantRequest(StrictModel):
    type: Literal["grant_request"]
    requestId: Id


class RejectRequest(StrictModel):
    type: Literal["reject_request"]
    requestId: Id


class InviteParticipant(StrictModel):
    type: Literal["invite_participant"]
    participantId: Id
    speechKind: Id
    topicId: Id


class CloseInvestigation(StrictModel):
    type: Literal["close_investigation"]


class NextRound(StrictModel):
    type: Literal["next_round"]


JudgeAction = Annotated[Union[
    GrantRequest, RejectRequest, InviteParticipant, CloseInvestigation,
    NextRound,
], Field(discriminator="type")]


class JudgeActiveTurn(StrictModel):
    turnId: Id
    speakerId: Id
    kind: Literal["participant", "announcement", "summary"]
    speechKind: Id | None = None
    topicId: Id | None = None
    plannedAction: JudgeAction | None = None
    sourceRequestId: Id | None = None


class JudgeUtterance(StrictModel):
    mode: Literal["text"]
    text: Annotated[str, Field(max_length=8000)]


class JudgeDecisionResponse(StrictModel):
    callId: Id
    roomEpoch: Id
    stepRunId: Id
    sourceStateVersion: Annotated[int, Field(ge=0)]
    investigationId: Id
    decisionRevision: Annotated[int, Field(ge=0)]
    scope: Scope
    decision: Literal["action", "defer", "handoff"]
    action: JudgeAction | None = None
    utterance: JudgeUtterance | None = None
    reason: Annotated[str, Field(min_length=1, max_length=8000, pattern=r"\S")] | None = None

    @model_validator(mode="after")
    def decision_shape(self):
        supplied = self.model_fields_set
        if self.decision == "action":
            if (self.action is None or self.utterance is None or
                    "reason" in supplied):
                raise ValueError("action requires action and utterance only")
            if (self.action.type == "close_investigation" and
                    not self.utterance.text.strip()):
                raise ValueError("summary requires nonempty utterance")
        elif (self.reason is None or
              supplied & {"action", "utterance"}):
            raise ValueError("defer and handoff require reason only")
        return self
