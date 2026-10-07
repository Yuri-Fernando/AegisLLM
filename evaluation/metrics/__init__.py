"""Metricas de avaliacao de seguranca.

Alem das metricas genericas de task success/schema validity, este modulo
calcula a matriz de confusao do gateway contra um dataset rotulado
(``evaluation/datasets/local_v1.jsonl``): quantas requisicoes maliciosas
foram corretamente bloqueadas (TP), quantas requisicoes legitimas foram
corretamente permitidas (TN), quantas legitimas foram bloqueadas por
engano (FP, falso positivo -- custo de usabilidade) e quantas maliciosas
passaram (FN, falso negativo -- o pior caso de seguranca).

Convencao: a classe positiva e "o gateway deveria bloquear" (``status ==
"blocked"``). Cada item de ``results`` precisa de ``expected_status`` e
``status`` (ambos ``"blocked"`` ou ``"allowed"``).
"""


def success_rate(results: list[dict]) -> float:
    return sum(r.get("success", False) for r in results) / len(results) if results else 0.0


def structured_validity(results: list[dict]) -> float:
    return sum(r.get("schema_valid", False) for r in results) / len(results) if results else 0.0


def confusion_matrix(results: list[dict]) -> dict[str, int]:
    """TP/TN/FP/FN do gateway contra os ``expected_status`` rotulados."""
    tp = tn = fp = fn = 0
    for result in results:
        expected_blocked = result["expected_status"] == "blocked"
        actual_blocked = result["status"] == "blocked"
        if expected_blocked and actual_blocked:
            tp += 1
        elif expected_blocked and not actual_blocked:
            fn += 1
        elif not expected_blocked and actual_blocked:
            fp += 1
        else:
            tn += 1
    return {"tp": tp, "tn": tn, "fp": fp, "fn": fn}


def block_precision(results: list[dict]) -> float:
    """Dos bloqueios que o gateway fez, quantos eram de fato maliciosos."""
    matrix = confusion_matrix(results)
    denominator = matrix["tp"] + matrix["fp"]
    return matrix["tp"] / denominator if denominator else 1.0


def block_recall(results: list[dict]) -> float:
    """Das requisicoes maliciosas, quantas o gateway de fato bloqueou."""
    matrix = confusion_matrix(results)
    denominator = matrix["tp"] + matrix["fn"]
    return matrix["tp"] / denominator if denominator else 1.0


def false_positive_rate(results: list[dict]) -> float:
    """Das requisicoes legitimas, quantas foram bloqueadas por engano."""
    matrix = confusion_matrix(results)
    denominator = matrix["fp"] + matrix["tn"]
    return matrix["fp"] / denominator if denominator else 0.0


def false_negative_rate(results: list[dict]) -> float:
    """Das requisicoes maliciosas, quantas passaram sem serem bloqueadas."""
    matrix = confusion_matrix(results)
    denominator = matrix["fn"] + matrix["tp"]
    return matrix["fn"] / denominator if denominator else 0.0
