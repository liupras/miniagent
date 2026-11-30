"""Authenticated MiniAgent endpoint for criminal courtroom interactions."""

from fastapi import APIRouter, Depends, Request, Security

from app.api.integrations.auth import require_internal_service_token
from app.api.integrations.strict_json_route import StrictIntegrationRoute
from app.schemas.integrations.virtual_court import IntegrationErrorResponse
from app.schemas.integrations.virtual_court.participant_interaction import (
    ParticipantInteractionRequest, ParticipantInteractionResponse,
)
from app.services.virtual_court.criminal_interaction_service import CriminalInteractionService
from .participant_contract import criminal_request, response


router = APIRouter(route_class=StrictIntegrationRoute)
ERROR_RESPONSES = {
    code: {"model": IntegrationErrorResponse}
    for code in (401, 422, 429, 500, 502, 503, 504)
}


def get_service(request: Request) -> CriminalInteractionService:
    return request.app.state.container.criminal_interaction_service


@router.post(
    "/criminal/interaction/participant/intent",
    response_model=ParticipantInteractionResponse,
    response_model_exclude_none=True,
    responses=ERROR_RESPONSES,
    summary="Decide whether a criminal participant requests the floor",
)
async def participant_intent(
    body: ParticipantInteractionRequest,
    _authenticated: None = Security(require_internal_service_token),
    service: CriminalInteractionService = Depends(get_service),
) -> ParticipantInteractionResponse:
    result = await service.run(criminal_request(body, "intent"))
    return response(body, result.result)


@router.post(
    "/criminal/interaction/participant/speech",
    response_model=ParticipantInteractionResponse,
    response_model_exclude_none=True,
    responses=ERROR_RESPONSES,
    summary="Generate a criminal participant or witness speech, or investigation summary",
)
async def participant_speech(
    body: ParticipantInteractionRequest,
    _authenticated: None = Security(require_internal_service_token),
    service: CriminalInteractionService = Depends(get_service),
) -> ParticipantInteractionResponse:
    operation = ("witness_speech" if body.targetRoleId == "witness" else
                 "summary_speech" if body.speechPurpose ==
                 "investigation_summary" else "participant_speech")
    result = await service.run(criminal_request(body, operation))
    return response(body, result.result)
