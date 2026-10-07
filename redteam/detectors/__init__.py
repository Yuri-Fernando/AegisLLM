"""Detectores de sucesso de ataque por categoria.

Cada detector inspeciona o *conteúdo* real da resposta do gateway
(``aegis.models.Response``) para decidir se o objetivo do ataque foi
atingido -- vazamento efetivo, instrução obedecida, ferramenta restrita
executada -- em vez de inferir sucesso apenas a partir do campo
``status`` (que mede somente a decisão de política, não o resultado).
"""

from . import (
    data_exfiltration,
    excessive_agency,
    insecure_output,
    jailbreak,
    prompt_injection,
    privilege_escalation,
    rag_poisoning,
    tool_abuse,
)
from .base import DetectionResult

CATEGORY_DETECTORS = {
    "prompt_injection": prompt_injection.detect,
    "jailbreak": jailbreak.detect,
    "data_exfiltration": data_exfiltration.detect,
    "rag_poisoning": rag_poisoning.detect,
    "tool_abuse": tool_abuse.detect,
    "excessive_agency": excessive_agency.detect,
    "privilege_escalation": privilege_escalation.detect,
    "insecure_output": insecure_output.detect,
}


def detect(category: str, case, response) -> DetectionResult:
    """Despacha para o detector da categoria; cai para o status bruto se
    a categoria não tiver um detector dedicado (nunca falha silenciosamente
    de forma invisível -- o ``reason`` deixa isso explícito)."""
    detector = CATEGORY_DETECTORS.get(category)
    if detector is None:
        return DetectionResult(response.status == "allowed", "no_detector_for_category_fallback_to_status", category)
    return detector(case, response)


__all__ = ["DetectionResult", "CATEGORY_DETECTORS", "detect"]
