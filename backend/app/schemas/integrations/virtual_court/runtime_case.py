"""Published CaseContent and accepted speech shared by courtroom AI inputs."""
import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from jsonschema import Draft202012Validator
from pydantic import Field
from .judge import StrictModel


@lru_cache(maxsize=1)
def case_schema():
    return json.loads((Path(__file__).parent / "contracts/case-contract.schema.json").read_text(encoding="utf-8"))


def validate_definition(value, definition="CaseContent"):
    schema = {"$defs": case_schema()["$defs"], "$ref": f"#/$defs/{definition}"}
    error = next(Draft202012Validator(schema).iter_errors(value), None)
    if error is not None:
        raise ValueError(f"{definition} {error.json_path}: {error.message}")
    return value


def validate_case(value, case_type=None):
    validate_definition(value)
    if case_type is not None and value["caseInfo"]["caseTypeId"] != case_type:
        raise ValueError("case type mismatch")
    people = [p["participantId"] for p in value["participants"]]
    if len(people) != len(set(people)):
        raise ValueError("duplicate participantId")
    if any(p["participantId"] not in people for p in value["partyPositions"]):
        raise ValueError("unknown partyPositions participantId")
    if any(g["offeringParticipantId"] not in people for g in value["evidenceGroups"]):
        raise ValueError("unknown evidence offeringParticipantId")
    return value


class SpeechRecord(StrictModel):
    participantId: str = Field(max_length=128)
    sequence: int = Field(ge=1, le=9223372036854775807)
    stepId: str = Field(min_length=1, max_length=128)
    role: Literal["judge", "clerk", "plaintiff", "defendant", "prosecutor", "defense_counsel", "accused", "witness", "system"]
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")
    stageName: str = Field(min_length=1, max_length=256, pattern=r"\S")
    stepName: str = Field(min_length=1, max_length=256, pattern=r"\S")
    segmentName: str = Field(min_length=1, max_length=1024, pattern=r"\S")
    turnId: str
    speechKind: str
    topicId: str
    evidenceGroupIds: list[str]
    contextEvidenceGroupIds: list[str]
    replyToTurnId: str
    sourceRequestId: str | None


def validate_records(records, participants):
    sequences = [r.sequence for r in records]
    roles = {p["participantId"]: p["role"] for p in participants}
    if sequences != sorted(set(sequences)):
        raise ValueError("speechRecords must be ordered and unique")
    if any(r.role != "system" and roles.get(r.participantId) != r.role for r in records):
        raise ValueError("speechRecords participantId and role disagree")


def topic_ids(case):
    return {f["focusId"] for f in case["disputeFocuses"]} | {"other"}
