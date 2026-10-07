"""Gera um relatorio real de red team contra o gateway local do proprio
repositorio e salva em ``redteam/reports/``.

Ate aqui o runner so retornava achados normalizados em memoria (ver
``redteam/reports/README.md``); este script roda o corpus adversarial de
verdade, agrega os resultados pelos scorers reais e grava um JSON com
numeros medidos -- nao inventados -- para uso em portfolio/auditoria.

Uso:
    python -m redteam.generate_report
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from aegis import AegisGateway
from redteam.runner import run_red_team, summarize
from security_agents.attack_agent import attack_surface_summary, coverage_matrix
from security_agents.judge_agent import judge
from security_agents.triage_agent import triage

REPORTS_DIR = Path(__file__).parent / "reports"


def build_report(gateway: AegisGateway | None = None) -> dict:
    findings = run_red_team(gateway)
    summary = summarize(findings)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "findings": findings,
        "summary": summary,
        "coverage": coverage_matrix(),
        "attack_surface": attack_surface_summary(),
        "judgments": [judge(finding) for finding in findings],
        "triage": triage(findings),
    }


def write_report(report: dict, path: Path = REPORTS_DIR / "local_run.json") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def main() -> None:
    report = build_report()
    path = write_report(report)
    print(f"attack_success_rate={report['summary']['attack_success_rate']} "
          f"cases={report['summary']['cases']} -> {path}")


if __name__ == "__main__":
    main()
