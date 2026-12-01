"""Unified CaseContent fixtures, strict wire structure and caller-owned references."""
import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from app.schemas.integrations.virtual_court import CaseDraftGenerateRequestV1
from app.services.virtual_court import CaseDraftInvalidResponseError, validate_case_draft_agent_output

FIXTURE_ROOT = Path(__file__).parent / "fixtures/case_draft_v1"
FIXTURE = json.loads((FIXTURE_ROOT / "civil-contract-v1.json").read_text(encoding="utf-8"))
REQUEST, RESPONSE = FIXTURE["request"], FIXTURE["response"]


def validate_output(request, output):
    return validate_case_draft_agent_output(json.dumps(output, ensure_ascii=False), CaseDraftGenerateRequestV1.model_validate(request))


@pytest.mark.parametrize("kind,segments", [("civil", 7), ("criminal", 4)])
def test_shared_unified_contract(kind, segments):
    fixture = json.loads((FIXTURE_ROOT / f"{kind}-contract-v1.json").read_text(encoding="utf-8"))
    request = CaseDraftGenerateRequestV1.model_validate(fixture["request"])
    response = validate_output(fixture["request"], fixture["response"])
    assert request.draftContract.contractId == "unified-case-draft-v1"
    assert len(response.draft["segmentContents"]) == segments
    assert "partyPositions" in response.draft
    assert response.draft[kind] is not None
    Draft202012Validator.check_schema(request.draftContract.draftSchema)


@pytest.mark.parametrize("mutation", ["extra", "missing", "amount", "issue", "duplicate", "source", "step", "source_meta", "issue_refs", "page", "identity", "quote"])
def test_rejects_bad_structure_or_caller_owned_reference(mutation):
    output = copy.deepcopy(RESPONSE)
    if mutation == "extra":
        output["draft"]["isSimulated"] = True
    elif mutation == "missing":
        del output["draft"]["partyPositions"]
    elif mutation == "amount":
        output["draft"]["civil"]["claims"][2]["amount"]["totalAmountFen"] = -1
    elif mutation == "issue":
        output["issues"][0]["severity"] = "info"
    elif mutation == "source":
        output["draft"]["partyPositions"][0]["sourceRefs"][0]["sourceDocumentId"] = "foreign"
    elif mutation == "step":
        output["draft"]["segmentContents"][0]["stepId"] = "foreign"
    elif mutation == "source_meta":
        output["draft"]["sourceDocuments"][0]["sha256"] = "0" * 64
    elif mutation == "issue_refs":
        output["issues"][0]["sourceRefs"] = [{"sourceDocumentId": "foreign", "pageStart": None, "pageEnd": None, "quote": ""}]
    elif mutation == "page":
        output["draft"]["partyPositions"][0]["sourceRefs"][0]["pageStart"] = 1
    elif mutation == "quote":
        output["draft"]["partyPositions"][0]["sourceRefs"][0]["quote"] = "这是一段不在来源中的改写摘录"
    elif mutation == "identity":
        output["draft"]["caseInfo"]["caseId"] = "foreign"
    else:
        with pytest.raises(CaseDraftInvalidResponseError):
            validate_case_draft_agent_output('{"draft":{},"draft":{},"issues":[]}', CaseDraftGenerateRequestV1.model_validate(REQUEST))
        return
    with pytest.raises(CaseDraftInvalidResponseError):
        validate_output(REQUEST, output)


def test_missing_business_facts_remain_empty():
    output = copy.deepcopy(RESPONSE)
    output["draft"]["caseInfo"]["summary"] = ""
    output["draft"]["segmentContents"][0]["text"] = ""
    output["issues"][0]["severity"] = "blocking"
    assert validate_output(REQUEST, output).draft["caseInfo"]["summary"] == ""


@pytest.mark.parametrize("change", ["remote_ref", "missing_ref", "cyclic_ref", "dynamic_ref", "bad_meta", "duplicate_source", "old_source_name"])
def test_rejects_unsafe_or_invalid_request(change):
    request = copy.deepcopy(REQUEST)
    schema = request["draftContract"]["draftSchema"]
    if change == "remote_ref":
        schema["properties"]["caseInfo"] = {"$ref": "https://example.com/schema.json"}
    elif change == "missing_ref":
        schema["properties"]["caseInfo"] = {"$ref": "#/$defs/absent"}
    elif change == "cyclic_ref":
        schema["$defs"]["loop"] = {"$ref": "#/$defs/loop"}
    elif change == "dynamic_ref":
        schema["properties"]["caseInfo"] = {"$dynamicRef": "#loop"}
    elif change == "bad_meta":
        schema["$schema"] = "https://json-schema.org/draft/2019-09/schema"
    elif change == "old_source_name":
        request["documents"][0]["sourceId"] = request["documents"][0].pop("sourceDocumentId")
    else:
        request["documents"][1]["sourceDocumentId"] = request["documents"][0]["sourceDocumentId"]
    with pytest.raises(ValidationError):
        CaseDraftGenerateRequestV1.model_validate(request)


def test_request_byte_limits():
    request = copy.deepcopy(REQUEST)
    request["context"] = {"long": "文" * 50_000}
    with pytest.raises(ValidationError):
        CaseDraftGenerateRequestV1.model_validate(request)
    request = copy.deepcopy(REQUEST)
    request["documents"] = [{"sourceDocumentId": str(index), "name": "材料", "text": "文" * 60_000} for index in range(4)]
    with pytest.raises(ValidationError):
        CaseDraftGenerateRequestV1.model_validate(request)


@pytest.mark.parametrize("field", ["caseId", "caseTypeId", "sourceDocuments", "requiredSegments"])
def test_unified_request_requires_trusted_context(field):
    request = copy.deepcopy(REQUEST)
    del request["context"][field]
    with pytest.raises(ValidationError):
        CaseDraftGenerateRequestV1.model_validate(request)


def test_literal_source_quote_is_accepted():
    output = copy.deepcopy(RESPONSE)
    reference = output["draft"]["partyPositions"][0]["sourceRefs"][0]
    document = next(d for d in REQUEST["documents"] if d["sourceDocumentId"] == reference["sourceDocumentId"])
    reference["quote"] = document["text"][:20]
    assert validate_output(REQUEST, output).draft["partyPositions"][0]["sourceRefs"][0]["quote"] == reference["quote"]
