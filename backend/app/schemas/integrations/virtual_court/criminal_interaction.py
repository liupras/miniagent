"""Criminal interaction HTTP contract. Case and room bindings stay outside model output."""

from typing import Any, Literal

from pydantic import Field, model_validator

from .judge import StrictModel
from .runtime_case import SpeechRecord, validate_case, validate_records


Operation = Literal["intent", "participant_speech", "summary_speech", "witness_speech"]
Role = Literal["judge", "prosecutor", "defense_counsel", "accused", "witness"]
Id = str
PARTY_ROLES = {"prosecutor", "defense_counsel", "accused"}
MODE_PARTY_ROLES = {
    "criminal_investigation": PARTY_ROLES,
    "criminal_debate": {"prosecutor", "defense_counsel"},
}
SPEECH_KINDS = {
    "criminal_investigation": {
        "question_accused", "question_witness", "present_evidence",
        "examine_evidence", "statement",
    },
    "criminal_debate": {"debate_statement", "rebuttal"},
}


class CriminalInteractionRequest(StrictModel):
    contractVersion: Literal["criminal-ai-v1"]
    operation: Operation
    callId: Id
    roomEpoch: Id
    stepId: Id
    stepRunId: Id
    sourceStateVersion: int = Field(ge=0)
    caseRevisionId: Id
    caseContentSha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    procedureRevisionId: str = Field(min_length=1, max_length=128)
    procedureSha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    targetParticipantId: Id
    targetRoleId: Role
    caseContent: dict[str, Any]
    interaction: dict[str, Any]
    speechRecords: list[SpeechRecord] = Field(max_length=512)

    @model_validator(mode="after")
    def consistent(self):
        validate_case(self.caseContent, "criminal")
        validate_records(self.speechRecords, self.caseContent["participants"])
        if any(not value or len(value) > 128 for value in (
            self.callId, self.roomEpoch, self.stepId, self.stepRunId,
            self.caseRevisionId, self.targetParticipantId,
        )):
            raise ValueError("missing or oversized binding ID")
        case = self.caseContent
        people = case.get("participants")
        if not isinstance(people, list) or any(not isinstance(p, dict) for p in people):
            raise ValueError("invalid participants")
        by_id = {p.get("participantId"): p.get("role") for p in people}
        if (len(by_id) != len(people) or
                by_id.get(self.targetParticipantId) != self.targetRoleId):
            raise ValueError("target participant and role disagree")
        state = self.interaction
        mode = state.get("mode")
        if (mode not in SPEECH_KINDS or state.get("status") not in
                {"ready", "awaiting_speech", "presenting"} or
                not state.get("investigationId") or
                not isinstance(state.get("decisionRevision"), int) or
                state["decisionRevision"] < 0 or
                not isinstance(state.get("roundIndex"), int) or
                state["roundIndex"] < 0):
            raise ValueError("invalid interaction state")
        if self.operation == "summary_speech" and (
                mode != "criminal_investigation" or
                state.get("summaryTask") != "法庭调查小结" or
                self.targetRoleId not in {"prosecutor", "defense_counsel"}):
            raise ValueError("invalid investigation summary target")
        turn = state.get("activeTurn")
        if self.operation == "intent":
            if (self.targetRoleId not in MODE_PARTY_ROLES[mode] or
                    (isinstance(turn, dict) and
                     (turn.get("kind") == "summary" or
                      turn.get("speakerId") == self.targetParticipantId))):
                raise ValueError("intent requires an eligible party")
        else:
            expected = "witness" if self.operation == "witness_speech" else None
            if ((expected is not None and self.targetRoleId != expected) or
                    (expected is None and self.targetRoleId not in
                     MODE_PARTY_ROLES[mode])):
                raise ValueError("speech role mismatch")
            if (self.operation == "witness_speech" and
                    mode != "criminal_investigation"):
                raise ValueError("witness can only speak in investigation")
            if (self.operation == "witness_speech" and
                    sum(item["participantId"] == self.targetParticipantId for item in
                        case["witnessProfiles"]) != 1):
                raise ValueError("witness profile missing")
            if (state["status"] != "awaiting_speech" or
                    not isinstance(turn, dict) or turn.get("kind") != "participant" or
                    turn.get("speakerId") != self.targetParticipantId or
                    not turn.get("turnId")):
                raise ValueError("speech requires the current turn")
        return self


class CriminalInteractionResponse(StrictModel):
    contractVersion: Literal["criminal-ai-v1"]
    operation: Operation
    callId: Id
    roomEpoch: Id
    stepRunId: Id
    sourceStateVersion: int
    investigationId: Id
    decisionRevision: int
    turnId: str | None = None
    result: dict[str, Any]
