"""Shared civil and criminal judge decision contract.

The route selects the court domain. The request names the current interaction
and the requested decision scope; model output never supplies room bindings.
"""

from typing import Annotated, Any, Literal, Union

from pydantic import Field, model_validator

from .judge import StrictModel


Id = Annotated[str, Field(min_length=1, max_length=128, pattern=r"\S")]
Sha256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Mode = Literal["civil_investigation", "criminal_investigation", "criminal_debate"]
Scope = Literal["auto", "request", "next", "summary"]


class JudgeParticipant(StrictModel):
    participantId: Id
    roleId: Id
    displayName: str


class JudgeTopic(StrictModel):
    topicId: Id
    text: str


class JudgeCaseContext(StrictModel):
    summary: str
    participants: list[JudgeParticipant]
    topics: list[JudgeTopic]
    # Case material differs by domain. Server builds and validates this material.
    domainData: dict[str, Any]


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
    status: Literal["ready"]
    decisionRevision: Annotated[int, Field(ge=0)]
    currentTopicId: Id | None
    displayedEvidenceGroupIds: list[Id]
    presentedEvidenceGroupIds: list[Id]
    pendingRequests: list[JudgeFloorRequest] = Field(max_length=100)
    allowedSpeakerRoles: list[Id]
    speechKinds: list[Id]
    roundIndex: Annotated[int, Field(ge=0)]
    roundLabels: list[str] = Field(max_length=20)
    activeTurn: None


class JudgeRecord(StrictModel):
    sequence: Annotated[int, Field(ge=1)]
    stepId: Id
    participantId: Id
    roleId: Id
    text: Annotated[str, Field(min_length=1, max_length=8000, pattern=r"\S")]
    turnId: Id | None
    speechKind: Id | None
    topicId: Id | None
    evidenceGroupIds: list[Id]
    contextEvidenceGroupIds: list[Id]


class JudgeDecisionRequest(StrictModel):
    callId: Id
    roomEpoch: Id
    stepId: Id
    stepRunId: Id
    sourceStateVersion: Annotated[int, Field(ge=0)]
    caseRevisionId: Id
    caseContentSha256: Sha256
    procedureVersionId: Id
    procedureSha256: Sha256
    courtTypeId: Literal["civil", "criminal"]
    targetParticipantId: Id
    investigationId: Id
    decisionRevision: Annotated[int, Field(ge=0)]
    scope: Scope
    requestId: Id | None = None
    interaction: JudgeInteraction
    caseContext: JudgeCaseContext
    records: list[JudgeRecord] = Field(max_length=512)

    @model_validator(mode="after")
    def current_decision(self):
        state = self.interaction
        if (self.investigationId != state.investigationId or
                self.decisionRevision != state.decisionRevision):
            raise ValueError("decision binding does not match interaction")
        if state.mode.startswith("civil_") != (self.courtTypeId == "civil"):
            raise ValueError("court domain does not match interaction mode")
        people = self.caseContext.participants
        person_ids = [person.participantId for person in people]
        topic_ids = [topic.topicId for topic in self.caseContext.topics]
        request_ids = [item.requestId for item in state.pendingRequests]
        if (len(person_ids) != len(set(person_ids)) or
                len(topic_ids) != len(set(topic_ids)) or
                len(request_ids) != len(set(request_ids))):
            raise ValueError("duplicate case or request ID")
        if not any(person.participantId == self.targetParticipantId and
                   person.roleId == "judge" for person in people):
            raise ValueError("target participant is not the judge")
        if (len(state.allowedSpeakerRoles) != len(set(state.allowedSpeakerRoles)) or
                len(state.speechKinds) != len(set(state.speechKinds)) or
                not state.allowedSpeakerRoles or not state.speechKinds):
            raise ValueError("invalid step speech configuration")
        if (state.currentTopicId is not None and
                state.currentTopicId not in topic_ids):
            raise ValueError("current topic is not in the case")
        if (len(state.displayedEvidenceGroupIds) !=
                len(set(state.displayedEvidenceGroupIds)) or
                len(state.presentedEvidenceGroupIds) !=
                len(set(state.presentedEvidenceGroupIds))):
            raise ValueError("duplicate evidence reference")
        if any(item.participantId not in person_ids or
               item.speechKind not in state.speechKinds or
               item.topicId is not None and item.topicId not in topic_ids
               for item in state.pendingRequests):
            raise ValueError("invalid pending request reference")
        sequences = [item.sequence for item in self.records]
        roles = {item.participantId: item.roleId for item in people}
        if sequences != sorted(set(sequences)) or any(
                roles.get(item.participantId) != item.roleId or
                item.topicId is not None and item.topicId not in topic_ids
                for item in self.records):
            raise ValueError("invalid courtroom records")
        if self.scope == "request":
            if not any(item.requestId == self.requestId and not item.locked
                       for item in state.pendingRequests):
                raise ValueError("selected request is not pending and unlocked")
        elif "requestId" in self.model_fields_set:
            raise ValueError("requestId is only valid for request scope")
        if self.scope == "summary" and state.pendingRequests:
            raise ValueError("summary requires no pending requests")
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
