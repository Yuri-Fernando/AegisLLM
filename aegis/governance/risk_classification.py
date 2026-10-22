"""Classificação de risco determinística e explicável (LOW / LIMITED / HIGH / PROHIBITED).

As regras são inspiradas na estrutura por níveis do EU AI Act (práticas vedadas no art. 5, domínios
de alto risco do Anexo III, obrigações de transparência do art. 50), mas a classificação é
*indicativa*: serve para triagem interna e deixa os motivos explícitos para revisão humana.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .common import RiskLevel, max_level

PROHIBITED_PRACTICES = {
    "social_scoring": "pontuação social de pessoas com tratamento prejudicial (ref. art. 5)",
    "subliminal_manipulation": "manipulação subliminar ou enganosa que distorce comportamento (ref. art. 5)",
    "exploit_vulnerabilities": "exploração de vulnerabilidades por idade, deficiência ou situação social (ref. art. 5)",
    "biometric_categorization_sensitive": "categorização biométrica para inferir atributos sensíveis (ref. art. 5)",
    "realtime_remote_biometric_id_public": "identificação biométrica remota em tempo real em espaço público (ref. art. 5)",
    "emotion_inference_workplace_education": "inferência de emoções em trabalho ou ensino (ref. art. 5)",
    "untargeted_face_scraping": "raspagem não direcionada de imagens faciais (ref. art. 5)",
}

HIGH_RISK_DOMAINS = {
    "employment": "emprego, recrutamento e gestão de trabalhadores (ref. Anexo III)",
    "credit_scoring": "avaliação de crédito e elegibilidade a serviços financeiros essenciais (ref. Anexo III)",
    "insurance_pricing": "precificação e avaliação de risco em seguros de vida e saúde (ref. Anexo III)",
    "education": "acesso, avaliação e monitoramento em educação (ref. Anexo III)",
    "essential_services": "acesso a serviços públicos e benefícios essenciais (ref. Anexo III)",
    "law_enforcement": "segurança pública e investigação (ref. Anexo III)",
    "migration_border": "migração, asilo e controle de fronteiras (ref. Anexo III)",
    "justice": "administração da justiça e processos democráticos (ref. Anexo III)",
    "biometric_identification": "identificação biométrica (ref. Anexo III)",
    "critical_infrastructure": "infraestrutura crítica (ref. Anexo III)",
    "healthcare_triage": "triagem e despacho de emergência e saúde (ref. Anexo III)",
}

INTERACTION_DOMAINS = {"customer_support", "chatbot", "content_generation", "synthetic_media"}


@dataclass(frozen=True)
class SystemProfile:
    """Fatos objetivos sobre o sistema de IA; a classificação depende só disto."""

    domain: str = "general"
    prohibited_practices: tuple[str, ...] = ()
    personal_data: bool = False
    sensitive_data: bool = False
    automated_decision: bool = False
    legal_or_similar_effect: bool = False
    human_oversight: bool = True
    interacts_with_people: bool = False
    generates_content: bool = False
    third_party_model: bool = False

    def __post_init__(self) -> None:
        unknown = set(self.prohibited_practices) - set(PROHIBITED_PRACTICES)
        if unknown:
            raise ValueError(f"práticas desconhecidas: {sorted(unknown)}")


@dataclass(frozen=True)
class RuleHit:
    rule_id: str
    level: RiskLevel
    reason: str


@dataclass(frozen=True)
class RiskClassification:
    level: RiskLevel
    hits: tuple[RuleHit, ...] = field(default_factory=tuple)
    note: str = "Classificação indicativa por regras determinísticas; requer revisão humana."

    @property
    def reasons(self) -> list[str]:
        return [f"{hit.rule_id}: {hit.reason}" for hit in self.hits]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["level"] = self.level.value
        data["hits"] = [{"rule_id": h.rule_id, "level": h.level.value, "reason": h.reason} for h in self.hits]
        return data


def classify(profile: SystemProfile) -> RiskClassification:
    hits: list[RuleHit] = []
    for practice in profile.prohibited_practices:
        hits.append(RuleHit("R-PROH-" + practice, RiskLevel.PROHIBITED, PROHIBITED_PRACTICES[practice]))
    if profile.domain in HIGH_RISK_DOMAINS:
        hits.append(RuleHit("R-HIGH-DOMAIN", RiskLevel.HIGH, HIGH_RISK_DOMAINS[profile.domain]))
    if profile.automated_decision and profile.legal_or_similar_effect:
        hits.append(RuleHit("R-HIGH-AUTODECISION", RiskLevel.HIGH,
                            "decisão automatizada com efeito jurídico ou similarmente significativo"))
    if profile.sensitive_data and profile.automated_decision:
        hits.append(RuleHit("R-HIGH-SENSITIVE", RiskLevel.HIGH, "decisão automatizada sobre dados sensíveis"))
    if profile.interacts_with_people or profile.domain in INTERACTION_DOMAINS:
        hits.append(RuleHit("R-LIM-TRANSPARENCY", RiskLevel.LIMITED,
                            "interage com pessoas: exige transparência sobre o uso de IA (ref. art. 50)"))
    if profile.generates_content:
        hits.append(RuleHit("R-LIM-GENERATED", RiskLevel.LIMITED, "gera conteúdo sintético que deve ser identificável"))
    if profile.personal_data:
        hits.append(RuleHit("R-LIM-PERSONAL-DATA", RiskLevel.LIMITED, "trata dados pessoais (LGPD)"))
    if profile.third_party_model:
        hits.append(RuleHit("R-LIM-THIRD-PARTY", RiskLevel.LIMITED, "depende de modelo de terceiros"))
    level = max_level(RiskLevel.LOW, *(hit.level for hit in hits))
    if not hits:
        hits.append(RuleHit("R-LOW-DEFAULT", RiskLevel.LOW, "nenhuma regra de risco elevado foi acionada"))
    return RiskClassification(level=level, hits=tuple(hits))
