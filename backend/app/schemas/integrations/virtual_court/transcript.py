"""TranscriptAPI V3 contracts using VirtualCourt domain names."""

from typing import Literal

from pydantic import Field, model_validator

from .runtime_case import SpeechRecord, validate_definition, validate_records

from .judge import (
    CONTENT_MAX_CODEPOINTS,
    StrictModel,
    Version,
    content_size,
    text_type,
)


TRANSCRIPT_MAX_CODEPOINTS = 64000
TRANSCRIPT_RESPONSE_MAX_BYTES = 524288
TranscriptRole = Literal["judge", "clerk", "plaintiff", "defendant",
                         "prosecutor", "defense_counsel", "accused", "witness", "system"]


class TranscriptOrganizedRecord(StrictModel):
    sequence: int = Field(ge=1, le=9223372036854775807)
    text: text_type(8000)


class TranscriptGenerateRequestV3(StrictModel):
    """Authoritative VirtualCourt metadata plus complete committed speeches."""

    stateVersion: Version
    caseRevisionId: str = Field(min_length=1, max_length=128)
    procedureId: str = Field(min_length=1, max_length=128)
    procedureRevisionId: str = Field(min_length=1, max_length=128)
    procedureName: str = Field(min_length=1, max_length=512)
    caseInfo: dict
    participants: list[dict] = Field(max_length=32)
    speechRecords: list[SpeechRecord] = Field(max_length=512)

    @model_validator(mode="after")
    def shape_and_content_budget(self):
        validate_definition(self.caseInfo, "CaseInfo")
        for p in self.participants:
            validate_definition(p, "Participant")
        participant_ids = [p["participantId"] for p in self.participants]
        if len(set(participant_ids)) != len(participant_ids):
            raise ValueError("duplicate participantId")
        validate_records(self.speechRecords, self.participants)
        size = content_size(self.caseInfo) + sum(content_size(p) for p in self.participants)
        size += sum(content_size(r.model_dump()) for r in self.speechRecords)
        if size > CONTENT_MAX_CODEPOINTS:
            raise ValueError("content_budget exceeded")
        return self


class TranscriptGenerateResponseV3(StrictModel):
    """One organized text result for every authoritative input record."""

    stateVersion: Version
    records: list[TranscriptOrganizedRecord] = Field(max_length=512)
