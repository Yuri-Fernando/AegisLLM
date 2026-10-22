"""Relatório consolidado de governança (Markdown) a partir do inventário, aprovações e auditoria."""
from __future__ import annotations

from collections import Counter

from .approval_workflow import ApprovalWorkflow
from .audit_trail import AuditTrail
from .common import NotFoundError, RiskLevel, iso, parse_iso, utc_now
from .model_inventory import ModelInventory


def build_report(inventory: ModelInventory, workflow: ApprovalWorkflow, audit: AuditTrail, *, now=None) -> str:
    moment = now or utc_now()
    records = inventory.list_models()
    by_risk = Counter(r.risk_level for r in records)
    by_approval = Counter(r.approval_status for r in records)
    overdue = inventory.overdue_reviews(now=moment)
    expiring, prohibited_live = [], []
    for record in records:
        if record.risk_level == RiskLevel.PROHIBITED.value and record.deployment_status in {"staging", "production"}:
            prohibited_live.append(record.model_id)
        try:
            approval = workflow.get(record.model_id)
        except NotFoundError:
            continue
        if approval["status"] in {"APPROVED", "RESTRICTED_APPROVED"} and approval["expires_at"]:
            if (parse_iso(approval["expires_at"]) - moment).days <= 30:
                expiring.append((record.model_id, approval["expires_at"]))
    chain_ok = audit.verify_chain()
    lines = [
        "# Relatório de governança de IA", "", f"Gerado em {iso(moment)}", "",
        f"- Sistemas no inventário: **{len(records)}**",
        f"- Integridade da trilha de auditoria: **{'íntegra' if chain_ok else 'ADULTERADA'}** "
        f"({len(audit.events())} eventos)",
        f"- Revisões vencidas ou não agendadas: **{len(overdue)}**",
        f"- Aprovações que expiram em até 30 dias: **{len(expiring)}**",
        f"- Sistemas PROHIBITED em staging/produção: **{len(prohibited_live)}**", "",
        "## Por classe de risco", "", "| Classe | Qtde |", "|---|---|",
    ]
    lines += [f"| {level} | {by_risk.get(level, 0)} |" for level in (*(lv.value for lv in RiskLevel), "UNASSESSED")]
    lines += ["", "## Por estado de aprovação", "", "| Estado | Qtde |", "|---|---|"]
    lines += [f"| {status} | {count} |" for status, count in sorted(by_approval.items())]
    lines += ["", "## Inventário", "", "| Modelo | Owner | Risco | Implantação | Aprovação | Próxima revisão |",
              "|---|---|---|---|---|---|"]
    lines += [f"| {r.model_id} | {r.owner} | {r.risk_level} | {r.deployment_status} | {r.approval_status} | "
              f"{r.next_review or '—'} |" for r in records]
    if overdue:
        lines += ["", "## Pendências de revisão", ""] + [f"- {r.model_id}" for r in overdue]
    if expiring:
        lines += ["", "## Aprovações perto do vencimento", ""] + [f"- {m}: {when}" for m, when in expiring]
    if prohibited_live:
        lines += ["", "## Alertas críticos", ""] + [f"- {m}: PROHIBITED em ambiente ativo" for m in prohibited_live]
    from .common import DISCLAIMER
    lines += ["", "> " + DISCLAIMER, ""]
    return "\n".join(lines)
