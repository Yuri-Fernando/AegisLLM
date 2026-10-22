# Changelog

Todas as mudanças notáveis deste projeto são documentadas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [0.3.0] - 2026-10-20 (working tree, ainda não commitado)

Construído sobre o conteúdo da 0.2.0 listado abaixo em `[Unreleased]`.

### Added

- `aegis/governance/`: plano de controle de governança de IA, em biblioteca padrão + SQLite:
  `model_inventory` (campos de dono, finalidade, dados, risco, implantação, aprovação e revisão),
  `risk_classification` (LOW/LIMITED/HIGH/PROHIBITED por regras explicáveis), `impact_assessment`
  (score 0-100, classe, decisão APPROVE/RESTRICTED/HUMAN_REVIEW_REQUIRED/REJECT, gera
  `AI_IMPACT_ASSESSMENT.md/.json`), `approval_workflow` (transições válidas, segregação de funções,
  aprovação vinculada ao hash da avaliação, expiração e revogação), `audit_trail` (append-only com hash
  encadeado), `policy_registry` (7 políticas padrão), `data_lineage` (grafo sem ciclos + export no formato
  OpenLineage), `compliance_mapping` (12 controles → NIST AI RMF, EU AI Act, LGPD, DAMA-DMBOK, apenas como
  evidência de apoio), `model_cards`, `data_cards`, `governance_report` e a fachada `GovernanceService`.
- CLI `python -m aegis governance ...` (`aegis governance` após instalar o pacote) incluindo `demo`.
- Rotas `/v1/governance` na API do gateway (404/403/409/422 mapeados a regras de governança) e a
  configuração `AEGIS_GOVERNANCE_DB`.
- `examples/governance/` com três sistemas de IA fictícios (LIMITED, HIGH, PROHIBITED), grafo de linhagem
  e data card de exemplo; `docs/governance.md`.
- 50 testes novos (`tests/test_governance.py`, `tests/test_governance_api_cli.py`): CRUD do inventário, os
  quatro níveis de risco, PROHIBITED bloqueado, transições inválidas, aprovação obsoleta/expirada/revogada,
  trilha adulterada, ciclo de linhagem, ausência de alegações de conformidade no mapeamento, API e CLI.

### Changed

- Versão do pacote e da API para 0.3.0; entrada `aegis` em `[project.scripts]`.
- Suíte: 65 → 115 testes passando; `ruff` e `mypy` limpos nos arquivos novos.

### Not done

- Pesos do score e intervalos de revisão não foram calibrados com especialistas.
- Export OpenLineage não foi validado contra Marquez/DataHub; referências normativas são indicativas.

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
