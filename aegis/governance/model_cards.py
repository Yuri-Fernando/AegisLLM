"""Model card gerado a partir do inventário e da avaliação. Nada é inventado: o que não foi informado
aparece como "Não informado"."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .common import DISCLAIMER
from .impact_assessment import AssessmentResult
from .model_inventory import ModelRecord

NOT_PROVIDED = "Não informado"


@dataclass(frozen=True)
class ModelCard:
    record: ModelRecord
    assessment: AssessmentResult | None = None
    intended_use: str | None = None
    out_of_scope_use: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)  # fornecidas por quem treinou/avaliou
    limitations: tuple[str, ...] = ()
    fairness_notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.record.to_dict(),
            "assessment": ({"score": self.assessment.score, "level": self.assessment.level.value,
                            "decision": self.assessment.decision, "hash": self.assessment.assessment_hash}
                           if self.assessment else None),
            "intended_use": self.intended_use or self.record.purpose,
            "out_of_scope_use": self.out_of_scope_use,
            "metrics": self.metrics,
            "limitations": list(self.limitations),
            "fairness_notes": self.fairness_notes,
        }

    def render_markdown(self) -> str:
        r = self.record
        lines = [
            f"# Model Card — `{r.model_id}` v{r.version}", "",
            "## Identificação", "",
            f"- Tipo: {r.model_type} · Provedor: {r.provider}",
            f"- Owner: {r.owner} · Negócio: {r.business_owner} · Técnico: {r.technical_owner}",
            f"- Implantação: {r.deployment_status} · Aprovação: {r.approval_status}",
            f"- Última revisão: {r.last_review or NOT_PROVIDED} · Próxima: {r.next_review or NOT_PROVIDED}", "",
            "## Uso pretendido", "", self.intended_use or r.purpose, "",
            "## Uso fora do escopo", "", self.out_of_scope_use or NOT_PROVIDED, "",
            "## Dados", "", f"- Dataset: {r.dataset}", f"- Dados pessoais: {'sim' if r.personal_data else 'não'}", "",
            "## Risco", "",
        ]
        if self.assessment:
            a = self.assessment
            lines += [f"- Score: {a.score}/100 · Classe: {a.level.value} · Decisão: {a.decision}",
                      f"- Hash da avaliação: `{a.assessment_hash}`"]
        else:
            lines.append(f"- Classe registrada: {r.risk_level} (sem avaliação de impacto anexada)")
        lines += ["", "## Métricas", ""]
        if self.metrics:
            lines += ["| Métrica | Valor |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(self.metrics.items())]
        else:
            lines.append(f"{NOT_PROVIDED} — nenhuma métrica foi fornecida; este documento não as estima.")
        lines += ["", "## Equidade", "", self.fairness_notes or NOT_PROVIDED, "", "## Limitações", ""]
        lines += [f"- {item}" for item in self.limitations] or [NOT_PROVIDED]
        lines += ["", "## Aviso", "", DISCLAIMER, ""]
        return "\n".join(lines)
