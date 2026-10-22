"""Fachada que compõe inventário, avaliação, aprovação, auditoria, políticas e linhagem."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from aegis.auth import Principal

from . import compliance_mapping, governance_report
from .approval_workflow import ApprovalVerification, ApprovalWorkflow
from .audit_trail import AuditTrail
from .common import NotFoundError
from .data_lineage import LineageGraph
from .impact_assessment import AssessmentInput, AssessmentResult, assess
from .model_cards import ModelCard
from .model_inventory import ModelInventory, ModelRecord
from .policy_registry import GovernanceContext, PolicyRegistry

SCHEMA = """
CREATE TABLE IF NOT EXISTS gov_assessments (model_id TEXT PRIMARY KEY, result_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gov_lineage (model_id TEXT PRIMARY KEY, graph_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gov_attestations (model_id TEXT NOT NULL, control_id TEXT NOT NULL, attested_by TEXT NOT NULL,
  PRIMARY KEY (model_id, control_id));
"""


def _result_from_json(raw: str) -> AssessmentResult:
    from .common import RiskLevel

    data = json.loads(raw)
    data["level"] = RiskLevel(data["level"])
    return AssessmentResult(**data)


class GovernanceService:
    def __init__(self, path: str | Path = ":memory:", policies: PolicyRegistry | None = None):
        self.connection = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.RLock()
        self.connection.executescript(SCHEMA)
        self.inventory = ModelInventory(self.connection)
        self.audit = AuditTrail(self.connection)
        self.workflow = ApprovalWorkflow(self.connection, self.inventory, self.audit)
        self.policies = policies or PolicyRegistry()

    # -- inventário ------------------------------------------------------------------------------
    def register_model(self, principal: Principal, record: ModelRecord) -> ModelRecord:
        with self._lock:
            created = self.inventory.register(record)
            self.audit.append(f"{principal.tenant_id}/{principal.user_id}", "MODEL_REGISTERED", record.model_id,
                              {"version": record.version, "owner": record.owner})
            return created

    # -- avaliação -------------------------------------------------------------------------------
    def assess(self, principal: Principal, data: AssessmentInput, *, now=None) -> AssessmentResult:
        with self._lock:
            self.inventory.get(data.system_id)
            result = assess(data, now=now)
            self.connection.execute("INSERT OR REPLACE INTO gov_assessments (model_id, result_json) VALUES (?, ?)",
                                    (data.system_id, json.dumps(result.to_dict(), ensure_ascii=False)))
            self.inventory.update(data.system_id, risk_level=result.level.value)
            self.audit.append(f"{principal.tenant_id}/{principal.user_id}", "ASSESSED", data.system_id,
                              {"assessment_hash": result.assessment_hash, "score": result.score,
                               "level": result.level.value, "decision": result.decision})
            # aprovação existente deixa de valer se a avaliação mudou
            try:
                self.workflow.verify(data.system_id, result.assessment_hash, now=now, enforce=True)
            except NotFoundError:
                pass
            return result

    def latest_assessment(self, model_id: str) -> AssessmentResult | None:
        row = self.connection.execute("SELECT result_json FROM gov_assessments WHERE model_id = ?",
                                      (model_id,)).fetchone()
        return _result_from_json(row[0]) if row else None

    # -- aprovação -------------------------------------------------------------------------------
    def submit(self, principal: Principal, model_id: str) -> dict[str, Any]:
        with self._lock:
            assessment = self.latest_assessment(model_id)
            if assessment is None:
                raise NotFoundError(f"sem avaliação de impacto para {model_id}")
            return self.workflow.submit(principal, assessment)

    def start_review(self, principal: Principal, model_id: str) -> dict[str, Any]:
        with self._lock:
            return self.workflow.start_review(principal, model_id)

    def approve(self, principal: Principal, model_id: str, reason: str, *, now=None) -> dict[str, Any]:
        with self._lock:
            assessment = self.latest_assessment(model_id)
            if assessment is None:
                raise NotFoundError(f"sem avaliação de impacto para {model_id}")
            return self.workflow.approve(principal, model_id, assessment.assessment_hash, reason, now=now)

    def reject(self, principal: Principal, model_id: str, reason: str) -> dict[str, Any]:
        with self._lock:
            return self.workflow.reject(principal, model_id, reason)

    def revoke(self, principal: Principal, model_id: str, reason: str) -> dict[str, Any]:
        with self._lock:
            return self.workflow.revoke(principal, model_id, reason)

    def verify_approval(self, model_id: str, *, now=None, enforce: bool = True) -> ApprovalVerification:
        with self._lock:
            assessment = self.latest_assessment(model_id)
            current = assessment.assessment_hash if assessment else ""
            return self.workflow.verify(model_id, current, now=now, enforce=enforce)

    # -- linhagem e atestações -------------------------------------------------------------------
    def set_lineage(self, principal: Principal, model_id: str, graph: LineageGraph) -> None:
        with self._lock:
            self.inventory.get(model_id)
            self.connection.execute("INSERT OR REPLACE INTO gov_lineage (model_id, graph_json) VALUES (?, ?)",
                                    (model_id, json.dumps(graph.to_dict(), ensure_ascii=False)))
            self.audit.append(f"{principal.tenant_id}/{principal.user_id}", "LINEAGE_SET", model_id,
                              {"nodes": len(graph.nodes), "edges": len(graph.edges)})

    def lineage(self, model_id: str) -> LineageGraph | None:
        row = self.connection.execute("SELECT graph_json FROM gov_lineage WHERE model_id = ?", (model_id,)).fetchone()
        return LineageGraph.from_dict(json.loads(row[0])) if row else None

    def attest(self, principal: Principal, model_id: str, control_id: str) -> None:
        """Pessoa atesta que a evidência externa de um controle existe (ex.: relatório de red team)."""
        with self._lock:
            self.inventory.get(model_id)
            control = compliance_mapping.CONTROL_INDEX.get(control_id)
            if control is None or not control.needs_attestation:
                raise ValueError(f"controle não aceita atestação: {control_id}")
            actor = f"{principal.tenant_id}/{principal.user_id}"
            self.connection.execute("INSERT OR REPLACE INTO gov_attestations VALUES (?,?,?)", (model_id, control_id, actor))
            self.audit.append(actor, "ATTESTED", model_id, {"control_id": control_id})

    # -- visões ----------------------------------------------------------------------------------
    def context(self, model_id: str, *, now=None) -> GovernanceContext:
        record = self.inventory.get(model_id)
        try:
            approval = self.workflow.get(model_id)
        except NotFoundError:
            approval = None
        verification = self.verify_approval(model_id, now=now, enforce=False) if approval else None
        attested = {row[0]: True for row in self.connection.execute(
            "SELECT control_id FROM gov_attestations WHERE model_id = ?", (model_id,))}
        return GovernanceContext(
            record=record, assessment=self.latest_assessment(model_id), approval=approval,
            verification=verification, lineage=self.lineage(model_id),
            audit_events=len(self.audit.events(model_id)), audit_chain_ok=self.audit.verify_chain(),
            external_evidence=attested, now=now)

    def policy_gate(self, model_id: str, *, now=None) -> dict[str, Any]:
        return self.policies.gate(self.context(model_id, now=now))

    def evidence_matrix(self, model_id: str, *, now=None) -> list[dict[str, Any]]:
        return compliance_mapping.evidence_matrix(self.context(model_id, now=now))

    def model_card(self, model_id: str, **extras: Any) -> ModelCard:
        return ModelCard(record=self.inventory.get(model_id), assessment=self.latest_assessment(model_id), **extras)

    def report(self, *, now=None) -> str:
        return governance_report.build_report(self.inventory, self.workflow, self.audit, now=now)
