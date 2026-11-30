"""Shared judge decision API for civil and criminal courtroom interactions."""

from fastapi import APIRouter, Depends, Request, Security
from fastapi.responses import JSONResponse

from app.api.integrations.auth import require_internal_service_token
from app.api.integrations.errors import integration_error_response
from app.api.integrations.strict_json_route import StrictIntegrationRoute
from app.schemas.integrations.virtual_court import (
    IntegrationErrorCode, IntegrationErrorResponse,
)
from app.schemas.integrations.virtual_court.interaction_judge import (
    JudgeDecisionRequest, JudgeDecisionResponse,
)
from app.services.virtual_court.interaction_judge_service import InteractionJudgeService


router = APIRouter(route_class=StrictIntegrationRoute)
ERROR_RESPONSES = {
    code: {"model": IntegrationErrorResponse}
    for code in (401, 422, 429, 500, 502, 503, 504)
}


def get_service(request: Request) -> InteractionJudgeService:
    return request.app.state.container.interaction_judge_service


async def _decide(body: JudgeDecisionRequest, domain: str,
                  service: InteractionJudgeService) -> JudgeDecisionResponse | JSONResponse:
    if body.courtTypeId != domain:
        return integration_error_response(
            status_code=422, code=IntegrationErrorCode.INVALID_REQUEST,
            message="法庭领域与接口路径不一致。", retryable=False,
            details={"field": "courtTypeId"})
    return await service.decide(body)


@router.post(
    "/civil/interaction/judge/decision",
    response_model=JudgeDecisionResponse,
    response_model_exclude_unset=True,
    responses=ERROR_RESPONSES,
    tags=["VirtualCourt Civil"],
)
async def civil_decision(
    body: JudgeDecisionRequest,
    _authenticated: None = Security(require_internal_service_token),
    service: InteractionJudgeService = Depends(get_service),
) -> JudgeDecisionResponse | JSONResponse:
    return await _decide(body, "civil", service)


@router.post(
    "/criminal/interaction/judge/decision",
    response_model=JudgeDecisionResponse,
    response_model_exclude_unset=True,
    responses=ERROR_RESPONSES,
    tags=["VirtualCourt Criminal"],
)
async def criminal_decision(
    body: JudgeDecisionRequest,
    _authenticated: None = Security(require_internal_service_token),
    service: InteractionJudgeService = Depends(get_service),
) -> JudgeDecisionResponse | JSONResponse:
    return await _decide(body, "criminal", service)
