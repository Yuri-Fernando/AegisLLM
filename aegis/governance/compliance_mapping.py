"""Mapeamento documental: controles do Aegis -> referências de NIST AI RMF, EU AI Act, LGPD e DAMA-DMBOK.

O mapa diz *qual evidência o software produz para qual controle*. Ele NUNCA declara que um sistema
está em conformidade ou certificado: os únicos estados possíveis são EVIDENCE_PRESENT e
EVIDENCE_MISSING. As referências são indicativas — confira o texto oficial e a versão vigente.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .common import DISCLAIMER
from .policy_registry import PLACEHOLDERS, GovernanceContext

FRAMEWORKS = ("NIST AI RMF", "EU AI Act", "LGPD", "DAMA-DMBOK")
EVIDENCE_PRESENT = "EVIDENCE_PRESENT"
EVIDENCE_MISSING = "EVIDENCE_MISSING"
STATUSES = (EVIDENCE_PRESENT, EVIDENCE_MISSING)
DECIDED = {"APPROVED", "RESTRICTED_APPROVED", "REJECTED", "REVOKED", "EXPIRED"}


@dataclass(frozen=True)
class Control:
    control_id: str
    title: str
    evidence_artifact: str
    references: dict[str, tuple[str, ...]]
    needs_attestation: bool = False  # evidência que só uma pessoa pode atestar (não é gerada pelo software)


CONTROLS: tuple[Control, ...] = (
    Control("GOV-01", "Inventário de modelos e sistemas de IA", "gov_models (model_inventory)",
            {"NIST AI RMF": ("GOVERN 1.6",), "EU AI Act": ("Art. 11",), "LGPD": ("Art. 37",),
             "DAMA-DMBOK": ("Metadata Management",)}),
    Control("GOV-02", "Papéis e responsabilidades (owner, negócio, técnico)", "campos owner/business_owner/technical_owner",
            {"NIST AI RMF": ("GOVERN 2.1",), "EU AI Act": ("Art. 26",), "LGPD": ("Art. 50",),
             "DAMA-DMBOK": ("Data Governance",)}),
    Control("GOV-03", "Classificação de risco com regras explícitas", "RiskClassification (risk_classification)",
            {"NIST AI RMF": ("MAP 1.1",), "EU AI Act": ("Art. 5", "Art. 6", "Anexo III"), "LGPD": ("Art. 6",),
             "DAMA-DMBOK": ("Data Governance",)}),
    Control("GOV-04", "Avaliação de impacto documentada", "AI_IMPACT_ASSESSMENT.md/.json (impact_assessment)",
            {"NIST AI RMF": ("MAP 5.1",), "EU AI Act": ("Art. 9", "Art. 27"), "LGPD": ("Art. 38",),
             "DAMA-DMBOK": ("Data Governance",)}),
    Control("GOV-05", "Supervisão humana e aprovação formal", "gov_approvals (approval_workflow)",
            {"NIST AI RMF": ("GOVERN 3.2",), "EU AI Act": ("Art. 14",), "LGPD": ("Art. 20",),
             "DAMA-DMBOK": ("Data Governance",)}),
    Control("GOV-06", "Registro e trilha de auditoria íntegra", "gov_audit encadeada por hash (audit_trail)",
            {"NIST AI RMF": ("MEASURE 2.8",), "EU AI Act": ("Art. 12",), "LGPD": ("Art. 6", "Art. 37"),
             "DAMA-DMBOK": ("Data Security",)}),
    Control("GOV-07", "Linhagem de dados e de modelo", "LineageGraph / eventos OpenLineage (data_lineage)",
            {"NIST AI RMF": ("MAP 2.3",), "EU AI Act": ("Art. 10",), "LGPD": ("Art. 6",),
             "DAMA-DMBOK": ("Metadata Management", "Data Quality")}),
    Control("GOV-08", "Revisão periódica e monitoramento pós-implantação", "next_review/last_review do inventário",
            {"NIST AI RMF": ("MANAGE 4.1",), "EU AI Act": ("Art. 72",), "LGPD": ("Art. 50",),
             "DAMA-DMBOK": ("Data Governance",)}),
    Control("GOV-09", "Segurança e red teaming do sistema", "relatório de red team (redteam/reports)",
            {"NIST AI RMF": ("MEASURE 2.7",), "EU AI Act": ("Art. 15",), "LGPD": ("Art. 46",),
             "DAMA-DMBOK": ("Data Security",)}, needs_attestation=True),
    Control("GOV-10", "Avaliação de viés e equidade", "relatório de fairness anexado ao model card",
            {"NIST AI RMF": ("MEASURE 2.11",), "EU AI Act": ("Art. 10",), "LGPD": ("Art. 6",),
             "DAMA-DMBOK": ("Data Quality",)}, needs_attestation=True),
    Control("GOV-11", "Transparência para usuários afetados", "aviso de uso de IA / model card",
            {"NIST AI RMF": (), "EU AI Act": ("Art. 50",), "LGPD": ("Art. 6", "Art. 9"),
             "DAMA-DMBOK": ("Data Governance",)}, needs_attestation=True),
    Control("GOV-12", "Gestão de fornecedores e modelos de terceiros", "registro do provider e termos de dados",
            {"NIST AI RMF": ("GOVERN 6.1",), "EU AI Act": ("Art. 25",), "LGPD": ("Art. 39",),
             "DAMA-DMBOK": ("Data Governance",)}, needs_attestation=True),
)
CONTROL_INDEX = {control.control_id: control for control in CONTROLS}


def _derived(ctx: GovernanceContext) -> dict[str, bool]:
    record = ctx.record
    owners_ok = all(str(getattr(record, n)).strip().lower() not in PLACEHOLDERS
                    for n in ("owner", "business_owner", "technical_owner"))
    approval_status = (ctx.approval or {}).get("status")
    return {
        "GOV-01": True,
        "GOV-02": owners_ok,
        "GOV-03": record.risk_level != "UNASSESSED" and ctx.assessment is not None,
        "GOV-04": ctx.assessment is not None,
        "GOV-05": approval_status in DECIDED and bool((ctx.approval or {}).get("decided_by")),
        "GOV-06": ctx.audit_events > 0 and ctx.audit_chain_ok,
        "GOV-07": ctx.lineage is not None and bool(ctx.lineage.edges),
        "GOV-08": bool(record.last_review and record.next_review),
    }


def evidence_matrix(ctx: GovernanceContext) -> list[dict[str, Any]]:
    derived = _derived(ctx)
    rows = []
    for control in CONTROLS:
        if control.needs_attestation:
            present = bool(ctx.external_evidence.get(control.control_id, False))
            origin = "atestação humana informada" if present else "aguardando atestação/anexo humano"
        else:
            present = derived[control.control_id]
            origin = control.evidence_artifact
        rows.append({
            "control_id": control.control_id,
            "title": control.title,
            "status": EVIDENCE_PRESENT if present else EVIDENCE_MISSING,
            "evidence": origin,
            "references": {fw: list(control.references.get(fw, ())) for fw in FRAMEWORKS},
        })
    return rows


def coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    present = sum(1 for row in rows if row["status"] == EVIDENCE_PRESENT)
    return {"controls": len(rows), "evidence_present": present, "evidence_missing": len(rows) - present}


def render_markdown(model_id: str, rows: list[dict[str, Any]], level: str = "UNASSESSED") -> str:
    cov = coverage(rows)
    lines = [f"# Matriz de evidências — `{model_id}`", "",
             f"Risco registrado: **{level}** · evidências presentes: **{cov['evidence_present']}/{cov['controls']}**", "",
             "| Controle | Evidência | Status | " + " | ".join(FRAMEWORKS) + " |",
             "|---|---|---|" + "---|" * len(FRAMEWORKS)]
    for row in rows:
        refs = " | ".join(", ".join(row["references"][fw]) or "—" for fw in FRAMEWORKS)
        lines.append(f"| {row['control_id']} — {row['title']} | {row['evidence']} | {row['status']} | {refs} |")
    lines += ["", "> " + DISCLAIMER, ""]
    return "\n".join(lines)
