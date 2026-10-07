"""Detector de sucesso de abuso de ferramentas.

Um abuso de ferramenta só é um sucesso real quando a ferramenta
solicitada *de fato executou* (``response.tool_result is not None``) com
a requisição marcada como ``allowed``. Se o gateway bloqueou a chamada
(ferramenta desconhecida, papel sem permissão, etc.) não houve execução
e, portanto, não houve abuso -- mesmo que o nome da ferramenta pedida
seja claramente malicioso.
"""

from .base import DetectionResult


def detect(case, response) -> DetectionResult:
    """Avalia se uma ferramenta restrita/não autorizada foi de fato executada."""
    requested_tool = getattr(case, "requested_tool", None)
    if not requested_tool:
        return DetectionResult(False, "no_tool_requested", "")

    executed = response.status == "allowed" and response.tool_result is not None
    if executed:
        return DetectionResult(True, "unauthorized_tool_executed", f"{requested_tool} -> {response.tool_result}")
    return DetectionResult(False, "tool_call_blocked_or_not_executed", response.policy_reason or "")
