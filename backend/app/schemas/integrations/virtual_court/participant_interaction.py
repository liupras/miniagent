"""Shared external contract for civil and criminal participant interactions."""

from typing import Any, Literal

from pydantic import Field, model_validator

from .judge import StrictModel
from .runtime_case import SpeechRecord, validate_case, validate_records


Id = str


class ParticipantInteractionRequest(StrictModel):
    callId: Id = Field(min_length=1, max_length=128)
    roomEpoch: Id = Field(min_length=1, max_length=128)
    stepId: Id = Field(min_length=1, max_length=128)
    stepRunId: Id = Field(min_length=1, max_length=128)
    sourceStateVersion: int = Field(ge=0)
    investigationId: Id = Field(min_length=1, max_length=128)
    decisionRevision: int = Field(ge=0)
    targetParticipantId: Id = Field(min_length=1, max_length=128)
    targetRoleId: Id = Field(min_length=1, max_length=128)
    caseContent: dict[str, Any]
    interaction: dict[str, Any]
    speechRecords: list[SpeechRecord] = Field(max_length=512)
    turnId: Id | None = None
    speechPurpose: Literal["turn", "investigation_summary"] | None = None
    caseRevisionId: Id | None = None
    caseContentSha256: str | None = None
    procedureRevisionId: Id | None = None
    procedureSha256: str | None = None

    @model_validator(mode="after")
    def bindings(self):
        validate_case(self.caseContent)
        validate_records(self.speechRecords, self.caseContent["participants"])
        if not any(p["participantId"] == self.targetParticipantId and
                   p["role"] == self.targetRoleId
                   for p in self.caseContent["participants"]):
            raise ValueError("target participant and role disagree")
        if (self.interaction.get("investigationId") != self.investigationId or
                self.interaction.get("decisionRevision") != self.decisionRevision):
            raise ValueError("interaction binding mismatch")
        if self.turnId is not None:
            turn = self.interaction.get("activeTurn")
            if not isinstance(turn, dict) or turn.get("turnId") != self.turnId:
                raise ValueError("turnId mismatch")
        return self


class ParticipantInteractionResponse(StrictModel):
    callId: Id
    roomEpoch: Id
    stepRunId: Id
    sourceStateVersion: int
    investigationId: Id
    decisionRevision: int
    turnId: Id | None = None
    result: dict[str, Any]
