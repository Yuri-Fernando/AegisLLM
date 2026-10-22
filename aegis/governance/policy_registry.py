"""Registro de políticas de governança e verificação determinística contra o contexto de um modelo."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .approval_workflow import ApprovalVerification
from .common import RiskLevel, parse_iso, utc_now
from .data_lineage import LineageGraph
from .impact_assessment import AssessmentResult
from .model_inventory import ModelRecord

PLACEHOLDERS = {"", "unassigned", "tbd", "n/a", "none", "todo"}


@dataclass
class GovernanceContext:
    """Tudo que as políticas e o mapeamento de evidências precisam saber sobre um modelo."""

    record: ModelRecord
    assessment: AssessmentResult | None = None
    approval: dict[str, Any] | None = None
    verification: ApprovalVerification | None = None
    lineage: LineageGraph | None = None
    audit_events: int = 0
    audit_chain_ok: bool = True
    external_evidence: dict[str, bool] = field(default_factory=dict)  # atestações fornecidas por pessoas
    now: Any = None


@dataclass(frozen=True)
class Policy:
    policy_id: str
    title: str
    severity: str  # BLOCKER | WARNING
    applies_to: tuple[str, ...]
    control_ids: tuple[str, ...]
    check: Callable[[GovernanceContext], tuple[bool, str]]


@dataclass(frozen=True)
class PolicyCheck:
    policy_id: str
    title: str
    severity: str
    passed: bool
    detail: str


def _owners(ctx: GovernanceContext) -> tuple[bool, str]:
    missing = [name for name in ("owner", "business_owner", "technical_owner")
               if str(getattr(ctx.record, name)).strip().lower() in PLACEHOLDERS]
    return (not missing, "responsáveis definidos" if not missing else f"responsáveis ausentes: {missing}")


def _has_assessment(ctx: GovernanceContext) -> tuple[bool, str]:
    return (ctx.assessment is not None,
            "avaliação de impacto registrada" if ctx.assessment else "sem avaliação de impacto")


def _prohibited_not_deployed(ctx: GovernanceContext) -> tuple[bool, str]:
    bad = ctx.record.risk_level == RiskLevel.PROHIBITED.value and ctx.record.deployment_status in {"staging", "production"}
    return (not bad, "sistema PROHIBITED fora de staging/produção" if not bad
            else "sistema PROHIBITED não pode estar em staging/produção")


def _high_requires_oversight(ctx: GovernanceContext) -> tuple[bool, str]:
    if ctx.assessment is None:
        return False, "sem avaliação para verificar supervisão humana"
    oversight = ctx.assessment.input["profile"]["human_oversight"]
    return (bool(oversight), "supervisão humana declarada" if oversight else "alto risco sem supervisão humana declarada")


def _personal_data_lineage(ctx: GovernanceContext) -> tuple[bool, str]:
    declared_in_assessment = bool(ctx.assessment and ctx.assessment.input["profile"]["personal_data"])
    if not (ctx.record.personal_data or declared_in_assessment):  # qualquer declaração de dado pessoal vale
        return True, "não trata dados pessoais"
    ok = ctx.lineage is not None and bool(ctx.lineage.nodes)
    return ok, "linhagem registrada para dados pessoais" if ok else "dados pessoais sem linhagem registrada"


def _production_requires_approval(ctx: GovernanceContext) -> tuple[bool, str]:
    if ctx.record.deployment_status != "production":
        return True, "não está em produção"
    ok = ctx.verification is not None and ctx.verification.valid
    return ok, "aprovação vigente" if ok else "produção exige aprovação vigente para a avaliação atual"


def _review_not_overdue(ctx: GovernanceContext) -> tuple[bool, str]:
    if ctx.record.deployment_status == "retired":
        return True, "modelo aposentado"
    if not ctx.record.next_review:
        return False, "próxima revisão não agendada"
    overdue = parse_iso(ctx.record.next_review) < (ctx.now or utc_now())
    return (not overdue, "revisão em dia" if not overdue else "revisão vencida")


ALL_LEVELS = tuple(level.value for level in RiskLevel) + ("UNASSESSED",)
DEFAULT_POLICIES = (
    Policy("POL-001", "Responsáveis definidos (owner, negócio, técnico)", "BLOCKER", ALL_LEVELS, ("GOV-02",), _owners),
    Policy("POL-002", "Avaliação de impacto registrada", "BLOCKER", ALL_LEVELS, ("GOV-04",), _has_assessment),
    Policy("POL-003", "Sistema PROHIBITED nunca em staging/produção", "BLOCKER", ("PROHIBITED",), ("GOV-03",),
           _prohibited_not_deployed),
    Policy("POL-004", "Alto risco exige supervisão humana declarada", "BLOCKER", ("HIGH",), ("GOV-05",),
           _high_requires_oversight),
    Policy("POL-005", "Dados pessoais exigem linhagem registrada", "WARNING", ALL_LEVELS, ("GOV-07",),
           _personal_data_lineage),
    Policy("POL-006", "Produção exige aprovação vigente (LIMITED/HIGH)", "BLOCKER", ("LIMITED", "HIGH"), ("GOV-05",),
           _production_requires_approval),
    Policy("POL-007", "Revisão periódica em dia", "WARNING", ALL_LEVELS, ("GOV-08",), _review_not_overdue),
)


class PolicyRegistry:
    def __init__(self, policies: tuple[Policy, ...] = DEFAULT_POLICIES):
        self._policies: dict[str, Policy] = {}
        for policy in policies:
            self.register(policy)

    def register(self, policy: Policy) -> None:
        if policy.policy_id in self._policies:
            raise ValueError(f"política duplicada: {policy.policy_id}")
        if policy.severity not in {"BLOCKER", "WARNING"}:
            raise ValueError("severity deve ser BLOCKER ou WARNING")
        self._policies[policy.policy_id] = policy

    def policies(self) -> list[Policy]:
        return list(self._policies.values())

    def evaluate(self, ctx: GovernanceContext) -> list[PolicyCheck]:
        level = ctx.record.risk_level
        results = []
        for policy in self._policies.values():
            if level not in policy.applies_to:
                continue
            passed, detail = policy.check(ctx)
            results.append(PolicyCheck(policy.policy_id, policy.title, policy.severity, passed, detail))
        return results

    def gate(self, ctx: GovernanceContext) -> dict[str, Any]:
        checks = self.evaluate(ctx)
        blockers = [c for c in checks if c.severity == "BLOCKER" and not c.passed]
        warnings = [c for c in checks if c.severity == "WARNING" and not c.passed]
        return {"passed": not blockers, "blockers": blockers, "warnings": warnings, "checks": checks}
