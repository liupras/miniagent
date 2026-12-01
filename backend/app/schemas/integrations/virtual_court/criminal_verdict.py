"""Frozen criminal-verdict-v1 transport contract."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from pydantic import Field, model_validator

from .judge import StrictModel
from .runtime_case import SpeechRecord, validate_case, validate_records, case_schema


@lru_cache(maxsize=2)
def _schema(name: str) -> Draft202012Validator:
    path = Path(__file__).parent / "contracts" / name
    registry = Registry().with_resource("https://virtualcourt.local/schemas/case-contract.schema.json", Resource.from_contents(case_schema()))
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")), registry=registry)


class CriminalVerdictRequest(StrictModel):
    contractVersion: Literal["criminal-verdict-v1"]
    decisionRunId: str
    roomEpoch: str
    stepRunId: str
    caseRevisionId: str
    caseContentSha256: str
    procedureRevisionId: str = Field(min_length=1, max_length=128)
    procedureSha256: str
    sourceStateVersion: int = Field(ge=0)
    basisSha256: str
    basis: dict[str, Any]

    @model_validator(mode="after")
    def valid_contract(self):
        error = next(_schema("criminal-verdict-request-v1.schema.json")
                     .iter_errors(self.model_dump(mode="json")), None)
        if error is not None:
            raise ValueError(f"verdict request {error.json_path}: {error.message}")
        basis = self.basis
        case = validate_case(basis["caseContent"], "criminal")
        records = [SpeechRecord.model_validate(r) for r in basis["speechRecords"]]
        validate_records(records, case["participants"])
        last = next((r for r in records if r.sequence == basis["lastStatementSequence"]), None)
        if last is None or last.role != "accused" or last.sequence != records[-1].sequence:
            raise ValueError("the accused's final statement is missing")
        material_ids = {m["materialId"] for g in case["evidenceGroups"] for m in g["materials"]}
        usage_ids = [u["materialId"] for u in basis["evidenceUsage"]]
        if set(usage_ids) != material_ids or len(usage_ids) != len(material_ids):
            raise ValueError("evidenceUsage must cover each case material exactly once")
        sequences = {r.sequence for r in records}
        if any(set(u["speechSequences"]) - sequences for u in basis["evidenceUsage"]):
            raise ValueError("unknown evidence speech sequence")
        return self


class CriminalVerdictResponse(StrictModel):
    contractVersion: Literal["criminal-verdict-v1"]
    decisionRunId: str
    roomEpoch: str
    stepRunId: str
    sourceStateVersion: int
    basisSha256: str
    status: Literal["decision", "handoff"]
    decision: dict[str, Any] | None = None
    handoffReason: str | None = None

    @model_validator(mode="after")
    def valid_contract(self):
        error = next(_schema("criminal-verdict-response-v1.schema.json")
                     .iter_errors(self.model_dump(mode="json", exclude_none=True)), None)
        if error is not None:
            raise ValueError(f"verdict response {error.json_path}: {error.message}")
        return self
