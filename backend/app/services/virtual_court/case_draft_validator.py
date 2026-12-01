"""Validate model output using the caller's draft schema."""

import re

from jsonschema import Draft202012Validator
from pydantic import ValidationError

from app.schemas.integrations.strict_json import strict_json
from app.schemas.integrations.virtual_court.case_draft import (
    RESPONSE_MAX_BYTES,
    CaseDraftGenerateResponseV1,
)

from .exceptions import CaseDraftInvalidResponseError


def validate_case_draft_agent_output(raw_output, request):
    try:
        data = strict_json(raw_output, max_bytes=RESPONSE_MAX_BYTES)
        response = CaseDraftGenerateResponseV1.model_validate(data)
        errors = Draft202012Validator(request.draftContract.draftSchema).iter_errors(response.draft)
        first = next(errors, None)
        if first is not None:
            path = "/".join(str(part) for part in first.absolute_path)
            raise ValueError(f"draft/{path}: {first.message}"[:800])
        if request.draftContract.contractId == "unified-case-draft-v1":
            validate_unified_references(response, request)
        return response
    except (ValidationError, TypeError, ValueError, UnicodeError, RecursionError, KeyError) as exc:
        field = "response"
        if isinstance(exc, ValidationError):
            field = ".".join(str(part) for part in exc.errors()[0]["loc"]) or field
        elif isinstance(exc, ValueError):
            field = str(exc)[:800]
        raise CaseDraftInvalidResponseError(
            params={"reason": "schema_validation_failed", "field": field}, cause=exc,
        ) from exc


def validate_unified_references(response, request):
    """Check caller-owned identities here; Server remains responsible for business readiness."""
    content, context = response.draft, request.context
    if (content["caseInfo"]["caseId"] != context["caseId"]
            or content["caseInfo"]["caseTypeId"] != context["caseTypeId"]):
        raise ValueError("draft/caseInfo: case identity differs from context")
    sources = {s["sourceDocumentId"]: s for s in context["sourceDocuments"]}
    seen = set()
    for source in content["sourceDocuments"]:
        identifier = source["sourceDocumentId"]
        trusted = sources.get(identifier)
        if identifier in seen or trusted is None or any(
            source[key] != trusted[key] for key in ("fileName", "sha256", "pageCount")
        ):
            raise ValueError("draft/sourceDocuments: unknown, duplicate or forged source metadata")
        seen.add(identifier)
    if seen != set(sources):
        raise ValueError("draft/sourceDocuments: copy the entire context directory")
    source_texts = {d.sourceDocumentId: re.sub(r"\s+", "", d.text) for d in request.documents}
    required = {s["stepId"]: s for s in context["requiredSegments"]}
    step_ids = set()
    for segment in content["segmentContents"]:
        step_id = segment["stepId"]
        if step_id in step_ids or step_id not in required or segment["speakerRole"] != required[step_id]["speakerRole"]:
            raise ValueError("draft/segmentContents: unknown or duplicate stepId or wrong role")
        step_ids.add(step_id)

    def walk(value):
        if isinstance(value, dict):
            for reference in value.get("sourceRefs", []):
                source = sources.get(reference["sourceDocumentId"])
                if source is None:
                    raise ValueError("sourceRefs: unknown sourceDocumentId")
                quote = re.sub(r"\s+", "", reference["quote"])
                if quote and quote not in source_texts[reference["sourceDocumentId"]]:
                    raise ValueError("sourceRefs.quote: not a literal source excerpt; leave quote empty")
                start, end = reference["pageStart"], reference["pageEnd"]
                if not (start is None and end is None):
                    if (start is None or end is None or source["pageCount"] is None
                            or not 1 <= start <= end <= source["pageCount"]):
                        raise ValueError("sourceRefs: page range outside source document")
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(content)
    walk({"issues": [issue.model_dump() for issue in response.issues]})
