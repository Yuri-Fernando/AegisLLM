"""Rotas de governança de IA (`/v1/governance`). Reaproveitam a autenticação bearer do gateway."""
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from aegis.governance import (
    AssessmentInput,
    GovernanceError,
    GovernanceService,
    InvalidTransitionError,
    ModelRecord,
    NotFoundError,
    PermissionDeniedError,
    StaleApprovalError,
)
from aegis.governance.compliance_mapping import coverage

Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")]
Text = Annotated[str, Field(min_length=1, max_length=500)]


class ModelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: Id
    owner: Text
    business_owner: Text
    technical_owner: Text
    purpose: Text
    model_type: Text
    provider: Text
    version: Text
    dataset: Text
    personal_data: bool
    deployment_status: str = "planned"


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: Id = "general"
    prohibited_practices: list[str] = Field(default_factory=list, max_length=10)
    personal_data: bool = False
    sensitive_data: bool = False
    automated_decision: bool = False
    legal_or_similar_effect: bool = False
    human_oversight: bool = True
    interacts_with_people: bool = False
    generates_content: bool = False
    third_party_model: bool = False


Rating = Annotated[int, Field(ge=0, le=3)]


class AssessmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: Text
    assessor: Text = "unassigned"
    profile: ProfileIn
    potential_harm: Rating = 0
    data_sensitivity: Rating = 0
    affected_population: Rating = 0
    bias_risk: Rating = 0
    privacy_risk: Rating = 0
    security_risk: Rating = 0
    explainability_requirement: Rating = 0


class ReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Text


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(404, str(exc))
    if isinstance(exc, PermissionDeniedError):
        return HTTPException(403, str(exc))
    if isinstance(exc, StaleApprovalError | InvalidTransitionError):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


def build_governance_router(service: GovernanceService, principal_dependency: Callable[..., Any]) -> APIRouter:
    router = APIRouter(prefix="/governance", tags=["governance"])
    Principal = Annotated[Any, Depends(principal_dependency)]

    def guarded(call: Callable[[], Any]) -> Any:
        try:
            return call()
        except (GovernanceError, ValueError) as exc:
            raise _http(exc) from exc

    @router.get("/models")
    def list_models(principal: Principal):
        return [r.to_dict() for r in service.inventory.list_models()]

    @router.post("/models", status_code=201)
    def register_model(payload: ModelIn, principal: Principal):
        return guarded(lambda: service.register_model(principal, ModelRecord.from_dict(payload.model_dump())).to_dict())

    @router.get("/models/{model_id}")
    def get_model(model_id: Id, principal: Principal):
        return guarded(lambda: service.inventory.get(model_id).to_dict())

    @router.post("/models/{model_id}/assessment")
    def assess_model(model_id: Id, payload: AssessmentIn, principal: Principal):
        data = {**payload.model_dump(), "system_id": model_id}
        return guarded(lambda: service.assess(principal, AssessmentInput.from_dict(data)).to_dict())

    @router.get("/models/{model_id}/assessment")
    def get_assessment(model_id: Id, principal: Principal):
        result = guarded(lambda: service.latest_assessment(model_id))
        if result is None:
            raise HTTPException(404, "sem avaliação de impacto")
        return result.to_dict()

    @router.post("/models/{model_id}/submit")
    def submit(model_id: Id, principal: Principal):
        return guarded(lambda: service.submit(principal, model_id))

    @router.post("/models/{model_id}/review")
    def review(model_id: Id, principal: Principal):
        return guarded(lambda: service.start_review(principal, model_id))

    @router.post("/models/{model_id}/approve")
    def approve(model_id: Id, payload: ReasonIn, principal: Principal):
        return guarded(lambda: service.approve(principal, model_id, payload.reason))

    @router.post("/models/{model_id}/reject")
    def reject(model_id: Id, payload: ReasonIn, principal: Principal):
        return guarded(lambda: service.reject(principal, model_id, payload.reason))

    @router.post("/models/{model_id}/revoke")
    def revoke(model_id: Id, payload: ReasonIn, principal: Principal):
        return guarded(lambda: service.revoke(principal, model_id, payload.reason))

    @router.get("/models/{model_id}/verification")
    def verification(model_id: Id, principal: Principal):
        return guarded(lambda: service.verify_approval(model_id, enforce=False).__dict__)

    @router.get("/models/{model_id}/policy-gate")
    def policy_gate(model_id: Id, principal: Principal):
        gate = guarded(lambda: service.policy_gate(model_id))
        return {"passed": gate["passed"], "blockers": [c.__dict__ for c in gate["blockers"]],
                "warnings": [c.__dict__ for c in gate["warnings"]]}

    @router.get("/models/{model_id}/evidence")
    def evidence(model_id: Id, principal: Principal):
        rows = guarded(lambda: service.evidence_matrix(model_id))
        return {"coverage": coverage(rows), "controls": rows}

    @router.get("/report", response_class=PlainTextResponse)
    def report(principal: Principal):
        return service.report()

    return router
