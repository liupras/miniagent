"""Dedicated V4 endpoints for the unified investigation agents."""

from time import perf_counter

from fastapi import APIRouter, Depends, Request, Security

from app.api.integrations.auth import require_internal_service_token
from app.api.integrations.strict_json_route import StrictIntegrationRoute
from app.core.logger_config import get_logger
from app.schemas.integrations.virtual_court import IntegrationErrorResponse
from app.schemas.integrations.virtual_court.participant_interaction import (
    ParticipantInteractionRequest, ParticipantInteractionResponse,
)
from app.services.virtual_court.investigation_service import InvestigationAgentService
from .participant_contract import civil_request, response


logger = get_logger(__name__)
router = APIRouter(route_class=StrictIntegrationRoute)
ERROR_RESPONSES = {
    code: {"model": IntegrationErrorResponse}
    for code in (401, 422, 429, 500, 502, 503, 504)
}


def get_investigation_service(request: Request):
    return request.app.state.container.investigation_agent_service


@router.post(
    "/civil/interaction/participant/intent",
    response_model=ParticipantInteractionResponse,
    response_model_exclude_none=True,
    responses=ERROR_RESPONSES,
    tags=["VirtualCourt Civil"],
    summary="Decide whether one party requests the floor",
)
async def participant_intent(
    body: ParticipantInteractionRequest,
    _authenticated: None = Security(require_internal_service_token),
    service: InvestigationAgentService = Depends(get_investigation_service),
) -> ParticipantInteractionResponse:
    started = perf_counter()
    result = await service.intent(civil_request(body, speech=False))
    logger.info("[InvestigationV4] intent: decision={}, records={}, elapsed_ms={:.1f}",
                result.decision, len(body.speechRecords), (perf_counter() - started) * 1000)
    choice = {"decision": result.decision}
    if result.decision == "request":
        choice.update(speechKind=result.speech_kind, topicId=result.topic_id)
        if result.reason is not None:
            choice["reason"] = result.reason
    return response(body, choice)


@router.post(
    "/civil/interaction/participant/speech",
    response_model=ParticipantInteractionResponse,
    response_model_exclude_none=True,
    responses=ERROR_RESPONSES,
    tags=["VirtualCourt Civil"],
    summary="Generate speech for an authorized party turn",
)
async def participant_speech(
    body: ParticipantInteractionRequest,
    _authenticated: None = Security(require_internal_service_token),
    service: InvestigationAgentService = Depends(get_investigation_service),
) -> ParticipantInteractionResponse:
    started = perf_counter()
    result = await service.speech(civil_request(body, speech=True))
    logger.info("[InvestigationV4] speech: records={}, speech_codepoints={}, elapsed_ms={:.1f}",
                len(body.speechRecords), len(result.speech), (perf_counter() - started) * 1000)
    return response(body, {"speech": result.speech, "evidenceGroupIds": []})
