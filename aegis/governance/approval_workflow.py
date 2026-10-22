"""Fluxo de aprovação humana vinculado ao hash da avaliação de impacto.

Regras: transições válidas apenas; quem submete não aprova (segregação de funções); só o papel
`admin` do gateway decide; a aprovação vale para UM hash de avaliação e expira (ou é revogada) se a
avaliação mudar; sistemas PROHIBITED/REJECT nunca são submetidos nem aprovados.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from aegis.auth import Principal

from .audit_trail import AuditTrail
from .common import GovernanceError, NotFoundError, RiskLevel, iso, parse_iso, utc_now
from .impact_assessment import AssessmentResult
from .model_inventory import DEFAULT_REVIEW_DAYS, ModelInventory

DECIDER_ROLES = {"admin"}
SUBMITTER_ROLES = {"analyst", "support", "admin"}
TRANSITIONS = {
    "NOT_SUBMITTED": {"SUBMITTED"},
    "SUBMITTED": {"IN_REVIEW"},
    "IN_REVIEW": {"APPROVED", "RESTRICTED_APPROVED", "REJECTED"},
    "APPROVED": {"REVOKED", "EXPIRED"},
    "RESTRICTED_APPROVED": {"REVOKED", "EXPIRED"},
    "REJECTED": {"SUBMITTED"},
    "REVOKED": {"SUBMITTED"},
    "EXPIRED": {"SUBMITTED"},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS gov_approvals (
  model_id TEXT PRIMARY KEY, assessment_hash TEXT NOT NULL, status TEXT NOT NULL,
  submitted_by TEXT NOT NULL, decided_by TEXT, reason TEXT, decided_at TEXT, expires_at TEXT,
  assessment_decision TEXT NOT NULL, assessment_level TEXT NOT NULL
);
"""


class StaleApprovalError(GovernanceError):
    """A avaliação mudou depois da submissão/aprovação."""


class InvalidTransitionError(GovernanceError):
    pass


class PermissionDeniedError(GovernanceError):
    pass


@dataclass(frozen=True)
class ApprovalVerification:
    valid: bool
    status: str
    code: str
    detail: str


def _actor(principal: Principal) -> str:
    return f"{principal.tenant_id}/{principal.user_id}"


class ApprovalWorkflow:
    def __init__(self, connection: sqlite3.Connection, inventory: ModelInventory, audit: AuditTrail):
        self.connection = connection
        self.inventory = inventory
        self.audit = audit
        self.connection.executescript(SCHEMA)

    # -- consulta --------------------------------------------------------------------------------
    def get(self, model_id: str) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT model_id, assessment_hash, status, submitted_by, decided_by, reason, decided_at, expires_at, "
            "assessment_decision, assessment_level FROM gov_approvals WHERE model_id = ?", (model_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"sem submissão para {model_id}")
        keys = ("model_id", "assessment_hash", "status", "submitted_by", "decided_by", "reason", "decided_at",
                "expires_at", "assessment_decision", "assessment_level")
        return dict(zip(keys, row, strict=True))

    # -- transições ------------------------------------------------------------------------------
    def submit(self, principal: Principal, assessment: AssessmentResult) -> dict[str, Any]:
        model_id = assessment.system_id
        self._require_role(principal, SUBMITTER_ROLES, "submit")
        self.inventory.get(model_id)
        if assessment.level is RiskLevel.PROHIBITED or assessment.decision == "REJECT":
            self.audit.append(_actor(principal), "SUBMIT_BLOCKED", model_id,
                              {"assessment_hash": assessment.assessment_hash, "level": assessment.level.value})
            raise GovernanceError("sistema classificado como PROHIBITED/REJECT não pode ser submetido")
        current = self._status(model_id)
        self._check_transition(current, "SUBMITTED")
        self.connection.execute(
            "INSERT OR REPLACE INTO gov_approvals (model_id, assessment_hash, status, submitted_by, decided_by, "
            "reason, decided_at, expires_at, assessment_decision, assessment_level) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (model_id, assessment.assessment_hash, "SUBMITTED", _actor(principal), None, None, None, None,
             assessment.decision, assessment.level.value))
        self.inventory.update(model_id, risk_level=assessment.level.value, approval_status="SUBMITTED")
        self.audit.append(_actor(principal), "SUBMITTED", model_id,
                          {"assessment_hash": assessment.assessment_hash, "score": assessment.score,
                           "level": assessment.level.value, "decision": assessment.decision}, commit=False)
        self.connection.commit()
        return self.get(model_id)

    def start_review(self, principal: Principal, model_id: str) -> dict[str, Any]:
        self._require_role(principal, DECIDER_ROLES, "start_review")
        record = self.get(model_id)
        if record["submitted_by"] == _actor(principal):
            raise PermissionDeniedError("quem submeteu não pode revisar (segregação de funções)")
        self._check_transition(record["status"], "IN_REVIEW")
        return self._set(model_id, "IN_REVIEW", principal, "REVIEW_STARTED", {})

    def approve(self, principal: Principal, model_id: str, current_assessment_hash: str, reason: str,
                *, now=None) -> dict[str, Any]:
        self._require_role(principal, DECIDER_ROLES, "approve")
        record = self.get(model_id)
        if record["submitted_by"] == _actor(principal):
            raise PermissionDeniedError("quem submeteu não pode aprovar (segregação de funções)")
        if not reason.strip():
            raise GovernanceError("justificativa é obrigatória para aprovar")
        # defesa em profundidade: mesmo com a tabela manipulada, PROHIBITED/REJECT nunca é aprovado
        if record["assessment_level"] == RiskLevel.PROHIBITED.value or record["assessment_decision"] == "REJECT":
            raise GovernanceError("sistema PROHIBITED/REJECT não pode ser aprovado")
        if current_assessment_hash != record["assessment_hash"]:
            self.audit.append(_actor(principal), "APPROVE_STALE", model_id,
                              {"submitted_hash": record["assessment_hash"], "presented_hash": current_assessment_hash})
            raise StaleApprovalError("a avaliação mudou desde a submissão; submeta novamente")
        target = "RESTRICTED_APPROVED" if record["assessment_decision"] == "RESTRICTED" else "APPROVED"
        self._check_transition(record["status"], target)
        moment = now or utc_now()
        days = DEFAULT_REVIEW_DAYS[record["assessment_level"]]
        expires = iso(moment + timedelta(days=days))
        updated = self._set(model_id, target, principal, "APPROVED" if target == "APPROVED" else "RESTRICTED_APPROVED",
                            {"reason": reason, "expires_at": expires, "assessment_hash": record["assessment_hash"]},
                            reason=reason, expires_at=expires, decided_at=iso(moment))
        self.inventory.mark_reviewed(model_id, now=moment)
        return updated

    def reject(self, principal: Principal, model_id: str, reason: str, *, now=None) -> dict[str, Any]:
        self._require_role(principal, DECIDER_ROLES, "reject")
        record = self.get(model_id)
        if not reason.strip():
            raise GovernanceError("justificativa é obrigatória para rejeitar")
        self._check_transition(record["status"], "REJECTED")
        return self._set(model_id, "REJECTED", principal, "REJECTED", {"reason": reason}, reason=reason,
                         decided_at=iso(now or utc_now()))

    def revoke(self, principal: Principal, model_id: str, reason: str) -> dict[str, Any]:
        self._require_role(principal, DECIDER_ROLES, "revoke")
        record = self.get(model_id)
        if not reason.strip():
            raise GovernanceError("justificativa é obrigatória para revogar")
        self._check_transition(record["status"], "REVOKED")
        return self._set(model_id, "REVOKED", principal, "REVOKED", {"reason": reason}, reason=reason)

    # -- verificação -----------------------------------------------------------------------------
    def verify(self, model_id: str, current_assessment_hash: str, *, now=None, enforce: bool = True) -> ApprovalVerification:
        """A aprovação ainda vale? Com `enforce`, invalida de fato (REVOKED/EXPIRED) e audita."""
        record = self.get(model_id)
        status = record["status"]
        if status not in {"APPROVED", "RESTRICTED_APPROVED"}:
            return ApprovalVerification(False, status, "NOT_APPROVED", "não há aprovação vigente")
        if current_assessment_hash != record["assessment_hash"]:
            if enforce:
                self._set(model_id, "REVOKED", None, "REVOKED_ASSESSMENT_CHANGED",
                          {"approved_hash": record["assessment_hash"], "current_hash": current_assessment_hash},
                          reason="avaliação alterada após a aprovação")
            return ApprovalVerification(False, "REVOKED" if enforce else status, "STALE_ASSESSMENT",
                                        "a avaliação mudou após a aprovação")
        if record["expires_at"] and parse_iso(record["expires_at"]) < (now or utc_now()):
            if enforce:
                self._set(model_id, "EXPIRED", None, "EXPIRED", {"expires_at": record["expires_at"]})
            return ApprovalVerification(False, "EXPIRED" if enforce else status, "EXPIRED",
                                        "aprovação expirada; reavaliar")
        return ApprovalVerification(True, status, "OK", "aprovação vigente para o hash de avaliação atual")

    # -- internos --------------------------------------------------------------------------------
    def _status(self, model_id: str) -> str:
        try:
            return self.get(model_id)["status"]
        except NotFoundError:
            return "NOT_SUBMITTED"

    @staticmethod
    def _check_transition(current: str, target: str) -> None:
        if target not in TRANSITIONS.get(current, set()):
            raise InvalidTransitionError(f"transição inválida: {current} -> {target}")

    @staticmethod
    def _require_role(principal: Principal, allowed: set[str], action: str) -> None:
        if principal.role not in allowed:
            raise PermissionDeniedError(f"papel '{principal.role}' sem permissão para {action}")

    def _set(self, model_id: str, status: str, principal: Principal | None, action: str, details: dict[str, Any],
             *, reason: str | None = None, expires_at: str | None = None, decided_at: str | None = None) -> dict[str, Any]:
        actor = _actor(principal) if principal else "system"
        self.connection.execute(
            "UPDATE gov_approvals SET status = ?, decided_by = COALESCE(?, decided_by), "
            "reason = COALESCE(?, reason), expires_at = COALESCE(?, expires_at), decided_at = COALESCE(?, decided_at) "
            "WHERE model_id = ?", (status, actor if principal else None, reason, expires_at, decided_at, model_id))
        self.inventory.update(model_id, approval_status=status)
        self.audit.append(actor, action, model_id, details, commit=False)
        self.connection.commit()
        return self.get(model_id)
