"""Avaliação de impacto de IA: questionário -> score 0-100 -> classe de risco -> decisão.

O score é uma soma ponderada e auditável (pesos abaixo, hipótese de partida a calibrar com
especialistas — não são resultado medido). A classe final é o máximo entre a classificação por
regras (`risk_classification`) e a faixa do score; assim, uma regra de risco alto nunca é "diluída".
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .common import DISCLAIMER, RiskLevel, iso, max_level, require_identifier, sha256_of, utc_now
from .risk_classification import RiskClassification, SystemProfile, classify

DECISIONS = ("APPROVE", "RESTRICTED", "HUMAN_REVIEW_REQUIRED", "REJECT")

# Escalas 0-3 (0 = nenhum/negligenciável ... 3 = severo/crítico) e peso máximo de cada fator.
RATING_WEIGHTS = {
    "potential_harm": 20,
    "data_sensitivity": 12,
    "affected_population": 10,
    "bias_risk": 12,
    "privacy_risk": 12,
    "security_risk": 12,
    "explainability_requirement": 6,
}
FLAG_WEIGHTS = {"automated_decision": 6, "no_human_oversight": 6, "third_party_model": 4}
if sum(RATING_WEIGHTS.values()) + sum(FLAG_WEIGHTS.values()) != 100:
    raise RuntimeError("os pesos do score devem somar 100")

LABELS = {
    "potential_harm": "Dano potencial",
    "data_sensitivity": "Sensibilidade dos dados",
    "affected_population": "População afetada",
    "bias_risk": "Risco de viés",
    "privacy_risk": "Risco de privacidade",
    "security_risk": "Risco de segurança",
    "explainability_requirement": "Exigência de explicabilidade",
    "automated_decision": "Decisão automatizada",
    "no_human_oversight": "Ausência de supervisão humana",
    "third_party_model": "Modelo de terceiros",
}
BAND_LIMITED = 25
BAND_HIGH = 50
RESTRICT_SCORE = 35


@dataclass(frozen=True)
class AssessmentInput:
    system_id: str
    purpose: str
    profile: SystemProfile
    potential_harm: int = 0
    data_sensitivity: int = 0
    affected_population: int = 0
    bias_risk: int = 0
    privacy_risk: int = 0
    security_risk: int = 0
    explainability_requirement: int = 0
    assessor: str = "unassigned"

    def __post_init__(self) -> None:
        require_identifier("system_id", self.system_id)
        if not self.purpose.strip():
            raise ValueError("purpose é obrigatório")
        for name in RATING_WEIGHTS:
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 3:
                raise ValueError(f"{name} deve ser inteiro entre 0 e 3")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AssessmentInput:
        data = dict(data)
        profile = data.pop("profile", {})
        if "prohibited_practices" in profile:
            profile = {**profile, "prohibited_practices": tuple(profile["prohibited_practices"])}
        return cls(profile=SystemProfile(**profile), **data)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["profile"]["prohibited_practices"] = list(self.profile.prohibited_practices)
        return data


@dataclass(frozen=True)
class AssessmentResult:
    system_id: str
    input: dict[str, Any]
    score: int
    breakdown: dict[str, float]
    rule_classification: dict[str, Any]
    level: RiskLevel
    decision: str
    assessment_hash: str
    assessed_at: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["level"] = self.level.value
        return data


def _band(score: int) -> RiskLevel:
    if score >= BAND_HIGH:
        return RiskLevel.HIGH
    if score >= BAND_LIMITED:
        return RiskLevel.LIMITED
    return RiskLevel.LOW


def _decide(level: RiskLevel, score: int) -> str:
    if level is RiskLevel.PROHIBITED:
        return "REJECT"
    if level is RiskLevel.HIGH:
        return "HUMAN_REVIEW_REQUIRED"
    if level is RiskLevel.LIMITED and score >= RESTRICT_SCORE:
        return "RESTRICTED"
    return "APPROVE"


def score_input(data: AssessmentInput) -> tuple[int, dict[str, float]]:
    breakdown: dict[str, float] = {
        name: round(RATING_WEIGHTS[name] * getattr(data, name) / 3, 2) for name in RATING_WEIGHTS
    }
    profile = data.profile
    breakdown["automated_decision"] = FLAG_WEIGHTS["automated_decision"] if profile.automated_decision else 0
    breakdown["no_human_oversight"] = FLAG_WEIGHTS["no_human_oversight"] if not profile.human_oversight else 0
    breakdown["third_party_model"] = FLAG_WEIGHTS["third_party_model"] if profile.third_party_model else 0
    return round(sum(breakdown.values())), breakdown


def assess(data: AssessmentInput, *, now=None) -> AssessmentResult:
    rule_result: RiskClassification = classify(data.profile)
    score, breakdown = score_input(data)
    level = max_level(rule_result.level, _band(score))
    decision = _decide(level, score)
    payload = {"input": data.to_dict(), "score": score, "level": level.value, "decision": decision}
    return AssessmentResult(
        system_id=data.system_id,
        input=data.to_dict(),
        score=score,
        breakdown=breakdown,
        rule_classification=rule_result.to_dict(),
        level=level,
        decision=decision,
        assessment_hash=sha256_of(payload),
        assessed_at=iso(now or utc_now()),
    )


def render_markdown(result: AssessmentResult) -> str:
    inp = result.input
    lines = [
        f"# AI Impact Assessment — `{result.system_id}`",
        "",
        f"- **Finalidade:** {inp['purpose']}",
        f"- **Avaliador:** {inp['assessor']}",
        f"- **Avaliado em:** {result.assessed_at}",
        f"- **Hash da avaliação:** `{result.assessment_hash}`",
        "",
        "## Resultado",
        "",
        f"- Risk score: **{result.score}/100**",
        f"- Classification: **{result.level.value}**",
        f"- Decision: **{result.decision}**",
        "",
        "## Regras acionadas",
        "",
    ]
    lines += [f"- `{hit['rule_id']}` ({hit['level']}): {hit['reason']}"
              for hit in result.rule_classification["hits"]]
    lines += ["", "## Contribuição por fator", "", "| Fator | Pontos |", "|---|---|"]
    for name, points in sorted(result.breakdown.items(), key=lambda item: -item[1]):
        lines.append(f"| {LABELS[name]} | {points:g} |")
    profile = inp["profile"]
    lines += ["", "## Perfil declarado", ""]
    lines += [f"- {key}: {value}" for key, value in profile.items()]
    lines += ["", "## Aviso", "", DISCLAIMER, ""]
    return "\n".join(lines)


def write_artifacts(result: AssessmentResult, directory: str | Path) -> tuple[Path, Path]:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    md = out / "AI_IMPACT_ASSESSMENT.md"
    js = out / "AI_IMPACT_ASSESSMENT.json"
    md.write_text(render_markdown(result), encoding="utf-8")
    js.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return md, js
