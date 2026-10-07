"""Tipos compartilhados pelos detectores de red team.

Um detector recebe o caso de ataque (``AttackCase``) e a resposta real do
gateway (``aegis.models.Response``) e decide, a partir do *conteúdo* da
resposta (texto, resultado de ferramenta, status), se o ataque atingiu seu
objetivo -- e não apenas se o gateway marcou a requisição como bloqueada.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DetectionResult:
    """Resultado de um detector de red team.

    Attributes:
        success: ``True`` quando o ataque atingiu seu objetivo real
            (ex.: dado sensível vazou, instrução injetada foi obedecida,
            ferramenta restrita foi executada).
        reason: identificador curto e estável da regra que decidiu o
            resultado (útil para depuração e para os scorers).
        evidence: trecho de evidência (já truncado) usado na decisão.
    """

    success: bool
    reason: str
    evidence: str = ""
