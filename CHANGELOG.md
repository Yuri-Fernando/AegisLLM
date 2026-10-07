# Changelog

Todas as mudanças notáveis deste projeto são documentadas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Unreleased]

### Added

- Detectores reais de red team por categoria de ataque em `redteam/detectors/`
  (`prompt_injection`, `jailbreak`, `data_exfiltration`, `rag_poisoning`,
  `tool_abuse`, `excessive_agency`, `privilege_escalation`, `insecure_output`):
  cada um inspeciona o texto/`tool_result` real da resposta do gateway para
  decidir se o ataque atingiu seu objetivo, em vez de inferir sucesso apenas
  pelo `status` bruto da requisição.
- Scorers agregados em `redteam/scorers/`: taxa de sucesso por categoria, por
  severidade e score ponderado por severidade (`severity_weighted_score`).
- `redteam/generate_report.py`: roda o corpus adversarial de verdade contra o
  gateway local do próprio repositório e grava um relatório JSON real em
  `redteam/reports/local_run.json` (achados, judgments, triage).
- `evaluation/metrics`: matriz de confusão (`confusion_matrix`) e métricas
  derivadas (`block_precision`, `block_recall`, `false_positive_rate`,
  `false_negative_rate`) do gateway contra o dataset rotulado local.
- `evaluation/runner.run_labeled_dataset`: executa `evaluation/datasets/local_v1.jsonl`
  de verdade contra o gateway e compara `status` real com `expected_status`.
- Gates opcionais de `false_positive_rate`/`false_negative_rate` em
  `evaluation/gates.py` (retrocompatíveis — ignorados se o relatório não tiver
  essas chaves).
- 42 testes novos (`tests/test_redteam_detectors.py`,
  `tests/test_evaluation_metrics.py`) cobrindo cada detector com um caso de
  ataque bem-sucedido e um caso de resposta segura, os scorers com agregação
  calculada à mão, e a matriz de confusão rodando contra o gateway real.

### Changed

- `redteam/runner.run_red_team`/`summarize` agora usam os detectores e scorers
  reais em vez da heurística anterior (`status == "allowed"`); mantêm as
  chaves históricas (`cases`, `attack_success_rate`, `blocked_rate`) para não
  quebrar `evaluation.runner` e `security_agents.orchestrator`.
- `evaluation/datasets/local_v1.jsonl` ganhou `expected_status` em todas as
  entradas e dois casos novos (benigno e `rag_poisoning`).
- `evaluation/baselines/local_v1.json` atualizado com os valores medidos
  (precisão/recall/FP/FN) do corpus local atual.

## [0.1.0] - Initial commit

- Gateway seguro, API FastAPI, dashboard local, Security Agents, benchmark e
  red team inicial (ver `README.md`).
