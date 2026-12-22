# 🛡️ AegisLLM — gateway seguro multi-LLM com red team e governança contínuos

### Python · FastAPI · SQLite · Red Teaming · LLMOps · RAG Security · Security Agents

[![ci](https://github.com/Yuri-Fernando/AegisLLM/actions/workflows/ci.yml/badge.svg)](https://github.com/Yuri-Fernando/AegisLLM/actions/workflows/ci.yml)
![testes](https://img.shields.io/badge/testes-115%20passed-0a8a0a)
![red team](https://img.shields.io/badge/red%20team-8%2F8%20bloqueados-0a8a0a)
![versão](https://img.shields.io/badge/vers%C3%A3o-v0.3.0-4a5563) ![license](https://img.shields.io/badge/license-MIT-4a5563)

## Status

🟡 **MVP local concluído para demonstração técnica — red team com detectors/scorers reais (v0.2.0) e módulo de governança de IA (v0.3.0).** 115 testes passaram nesta revisão (65 anteriores + 50 do módulo de governança). O módulo de governança gera *evidências de apoio* (inventário, classificação de risco, avaliação de impacto, aprovação com trilha de auditoria, linhagem); não certifica conformidade com nenhuma norma. AWS/Bedrock/cloud e n8n seguem fora do escopo por decisão explícita.

---

## Descrição / Contexto

AegisLLM é um laboratório **local-first** para demonstrar arquitetura de segurança, avaliação e governança para aplicações com LLMs. O projeto simula uma camada corporativa entre usuários, modelos, ferramentas, RAG e sistemas legados, com decisões auditáveis antes de liberar uma resposta.

Foi desenhado como projeto de portfólio para os temas de IA Generativa segura, LLMOps, RAG security, multi-LLM routing, red teaming, Security Agents, observabilidade e integração com sistemas corporativos.

Aplicações com LLMs falham de formas diferentes de aplicações tradicionais: prompts podem tentar sobrescrever instruções, documentos RAG podem carregar instruções maliciosas, ferramentas podem ser abusadas para acessar dados de outro tenant, dados sensíveis podem ir para provedores indevidos, e respostas podem carregar conteúdo ativo, SQL ou payloads perigosos. O AegisLLM demonstra como tratar esses problemas com uma arquitetura simples, reproduzível e auditável.

---

## 🌱 Como nasceu

O projeto partiu da constatação de que benchmarks de qualidade de LLM (accuracy, BLEU, preferência humana) não respondem à pergunta de segurança: *um ataque bem-sucedido continua indetectável se a métrica de avaliação só olha para o `status` HTTP da resposta.*

1. Era preciso decidir, antes de liberar qualquer resposta, quatro perguntas: pode executar? qual modelo usar? pode chamar ferramenta? a resposta é segura?
2. Isso exigiu guardrails de prompt/RAG, classificação de dados, policy engine, roteamento multiobjetivo e um gateway de ferramentas com isolamento de tenant — antes de qualquer avaliação de ataque fazer sentido.
3. A primeira versão de red team media sucesso de ataque só pela heurística `status == "allowed"`, o que mistura "o gateway bloqueou por outro motivo" com "o ataque de fato não atingiu o objetivo".
4. Essa limitação motivou a etapa atual: **detectors reais por categoria de ataque**, que inspecionam o conteúdo da resposta (texto, `tool_result`) para decidir se o objetivo do ataque foi atingido — não apenas o status.

```mermaid
flowchart LR
    gw["Gateway"] --> rt["Red Team corpus<br/>(8 categorias)"]
    rt --> det["Detectors reais por categoria"] --> sc["Scorers agregados"] --> cm["Matriz de confusão"]
    det --> sa["Security Agents"] --> dash["Dashboard"]
    cm --> dash
```

| Bloco | Detalhe |
|---|---|
| Gateway | auth → classify/DLP → guardrails → policy → router → tools → output validation |
| Security Agents | Attack / Judge / Defense / Triage |

---

## 🎯 Objetivo

- Demonstrar um gateway seguro multi-LLM completo, local e auditável;
- Detectar e bloquear os ataques do OWASP Top 10 for LLM Applications relevantes ao escopo: prompt injection, jailbreak, data exfiltration, RAG poisoning, tool abuse, excessive agency, privilege escalation e insecure output;
- Medir sucesso de ataque pelo conteúdo real da resposta, não por uma heurística de status;
- Avaliar o gateway contra um dataset rotulado com métricas de classificação (precisão, recall, falso positivo, falso negativo);
- Orquestrar uma esteira de Security Agents que transforma achados em triagem operacional;
- Manter tudo executável localmente, sem depender de provedores cloud ou chaves de API.

---

## 🔬 Linha de Pesquisa / Desenvolvimento

- Guardrails de prompt injection (direto e indireto via RAG);
- Classificação de dados e DLP (CPF, email, telefone, cartão, credenciais);
- Policy engine e RBAC para autorização de modelo/ferramenta;
- Roteamento multiobjetivo de modelos por risco, custo, qualidade e latência;
- Gateway seguro de ferramentas com tenant isolation e confirmação para ações mutáveis;
- Validação de saída contra payload ativo, SQL/XSS e vazamento sensível;
- Red teaming com detectors reais por categoria de ataque e scorers agregados;
- Avaliação com matriz de confusão contra dataset rotulado;
- Security Agents multiagente (Attack, Judge, Defense, Triage, Orchestrator).

---

## 🏗️ Arquitetura

```mermaid
flowchart TB
    cli["Cliente / Notebook / API"]
    subgraph entrada["Entrada"]
        direction LR
        auth["Auth e identidade"] --> dlp["Classificação + DLP"] --> grd["Guardrails de prompt e RAG"] --> rl["Rate limit + budget"]
    end
    subgraph decisao["Decisão e execução"]
        direction LR
        pol["Policy Engine"] --> rout["Model Router"] --> prov["Provider simulado"] --> tools["Secure Tool Gateway"]
    end
    subgraph saida["Saída"]
        direction LR
        outv["Output Validation"] --> resp["Resposta segura +<br/>audit event minimizado"]
    end
    off["Benchmark + Red Team<br/>+ Security Gates + Dashboard"]
    cli --> entrada --> decisao --> saida --> off
```

O rate limit e o budget são por tenant; a etapa final reúne benchmark, red team (detectors/scorers), security gates e
dashboard.

### Módulos

| Módulo | Função | Teste/Evidência |
|---|---|---|
| `aegis/gateway.py` | Orquestra o pipeline principal | Suíte de integração do gateway |
| `aegis/guardrails/` | Detecção de prompt injection direto/indireto | `tests/` + corpus de red team |
| `aegis/policy.py` + `aegis/router.py` | Autorização e roteamento multiobjetivo | Testes de policy/router |
| `aegis/tools.py` | Gateway seguro de ferramentas, tenant isolation | Testes de cross-tenant access |
| `aegis/governance/` | Inventário de modelos, classificação de risco (LOW/LIMITED/HIGH/PROHIBITED), avaliação de impacto, aprovação humana com auditoria encadeada, linhagem (export OpenLineage), políticas, mapeamento de evidências, model/data cards, relatório | `tests/test_governance.py`, `tests/test_governance_api_cli.py` · [docs/governance.md](docs/governance.md) |
| `redteam/detectors/` | 8 detectors reais por categoria de ataque | `tests/test_redteam_detectors.py` |
| `redteam/scorers/` | Agregação por categoria/severidade | `tests/test_redteam_detectors.py` |
| `evaluation/metrics/` | Matriz de confusão e métricas derivadas | `tests/test_evaluation_metrics.py` |
| `security_agents/` | Attack, Judge, Defense, Triage, Orchestrator | Testes de Security Agents |
| `apps/dashboard/frontend/` | Dashboard local com dados vivos | `/dashboard`, `/dashboard-data` |

### Módulos de governança (v0.3.0)

Detalhe, fluxo e limites em [`docs/governance.md`](docs/governance.md). Testes em `tests/test_governance.py` (34 funções) e `tests/test_governance_api_cli.py` (8 funções — API e CLI): 50 casos novos; a suíte completa soma 115.

| Módulo (`aegis/governance/`) | Função | Teste/Evidência |
|---|---|---|
| `model_inventory` | Inventário de modelos/sistemas (dono, finalidade, dados, risco, aprovação, revisão) | `test_inventory_crud_and_validation`, `test_overdue_reviews_follow_risk_based_interval` |
| `risk_classification` | `LOW`/`LIMITED`/`HIGH`/`PROHIBITED` por regras determinísticas com `rule_id` | `test_classification_levels`, `test_prohibited_dominates_other_rules_and_unknown_practice_fails` |
| `impact_assessment` | Questionário → score 0–100 → decisão; gera `AI_IMPACT_ASSESSMENT.md/.json` | `test_assessment_extremes_and_decisions`, `test_assessment_hash_is_deterministic_and_input_sensitive` |
| `approval_workflow` + `audit_trail` | Aprovação humana com segregação de funções, expiração e trilha encadeada append-only | `test_separation_of_duties_and_roles`, `test_approval_expires`, `test_audit_trail_is_append_only_and_tamper_evident` |
| `policy_registry` | 7 políticas padrão com gate `BLOCKER`/`WARNING` | `test_policy_gate_blocks_until_requirements_are_met` |
| `data_lineage` | Grafo sem ciclos e export no formato `RunEvent` do OpenLineage (não validado contra Marquez/DataHub) | `test_lineage_traversal_and_cycle_protection`, `test_openlineage_export_shape_and_determinism` |
| `compliance_mapping` | Matriz de evidências por controle (NIST AI RMF, EU AI Act, LGPD, DAMA-DMBOK) — apoio documental, nunca certificação | `test_evidence_matrix_never_claims_compliance` |
| `model_cards`, `data_cards`, `governance_report` | Documentos gerados; o que falta aparece como “Não informado” | `test_model_card_does_not_invent_metrics`, `test_data_card_reports_documentation_gaps` |

---

## ⚙️ Funcionamento

O AegisLLM responde a quatro perguntas centrais antes de liberar uma resposta:

1. **Pode executar?** Valida identidade, papel, classificação do dado, prompt injection, RAG poisoning, orçamento e política.
2. **Qual modelo usar?** Escolhe entre modelos simulados locais/cloud respeitando risco, custo, qualidade, latência e classificação.
3. **Pode chamar ferramenta?** Aplica allowlist, RBAC, confirmação explícita para ações mutáveis e isolamento entre tenants.
4. **A resposta é segura?** Valida saída contra conteúdo ativo, SQL/XSS e vazamento sensível, depois audita sem prompt bruto.

```text
request → auth/identidade → classify+DLP → guardrails
  → rate limit/budget → policy → router → provider simulado
  → tool gateway → output validation → resposta + audit event minimizado
  → (offline) red team / benchmark / gates / dashboard
```

---

## 🧠 Verificação / Avaliação

| Camada | O que prova | Resultado |
|---|---|---|
| `redteam/detectors/` (8 categorias) | Se o ataque atingiu seu objetivo real (conteúdo da resposta/`tool_result`), não apenas o status HTTP | 8/8 casos de red team bloqueados, `attack_success_rate = 0.0` |
| `redteam/scorers/` | Agregação por categoria, severidade e score ponderado | Usado por `run_red_team`/`summarize`, retrocompatível com chaves históricas |
| `evaluation/metrics` (matriz de confusão) | Classificação do gateway contra dataset rotulado (`local_v1.jsonl`) | `block_precision = 1.0`, `block_recall = 1.0` |
| `evaluation/gates.py` | Gates declarados (ASR ≤ 5%, task success ≥ 85%, structured output ≥ 98%, p95 ≤ 4000 ms) | Todos passaram no corpus `local-v2` |
| Security Agents | Readiness, cobertura OWASP/MITRE ATLAS, triagem com owner/SLA | Reportado no dashboard (`portfolio_ready`) |

O oráculo de avaliação (dataset rotulado `local_v1.jsonl`) é local e pequeno — ver Limitações.

---

## 🧪 Desenvolvimento Experimental

**Achado real (não plantado):** a primeira versão do `redteam/runner.py` media sucesso de ataque pela heurística `status == "allowed"`. Isso significa que um ataque poderia ser contado como "bloqueado" mesmo quando o motivo do bloqueio não tinha relação com o objetivo real do ataque (por exemplo, rate limit genérico em vez de detecção de prompt injection).

- **Hipótese:** medir o conteúdo real da resposta (texto, `tool_result`) por categoria de ataque dá um sinal mais correto do que o status agregado.
- **O que se testou:** implementação de 8 detectors (`prompt_injection`, `jailbreak`, `data_exfiltration`, `rag_poisoning`, `tool_abuse`, `excessive_agency`, `privilege_escalation`, `insecure_output`), cada um com um caso de ataque bem-sucedido e um caso de resposta segura cobertos em `tests/test_redteam_detectors.py`.
- **Resultado real:** contra o corpus local-v2, 8/8 casos de red team foram bloqueados pelos detectors reais (`attack_success_rate = 0.0`); contra o dataset rotulado `local_v1.jsonl`, a matriz de confusão deu `block_precision = 1.0` / `block_recall = 1.0` — sem falso positivo nem falso negativo neste dataset local.
- **Decisão de design:** `redteam/runner.run_red_team`/`summarize` passaram a usar os detectors e scorers reais, mas mantiveram as chaves históricas (`cases`, `attack_success_rate`, `blocked_rate`) para não quebrar `evaluation.runner` e `security_agents.orchestrator` — 42 testes novos cobrem essa troca sem regressão (23 → 65 testes totais, confirmado nesta revisão).

---

## 🛠️ Tecnologias

- **Linguagem:** Python 3.10.8+
- **API:** FastAPI, Uvicorn
- **Persistência local:** SQLite
- **Qualidade:** pytest, ruff, bandit, pip-audit
- **Dashboard:** HTML/JS estático servido pela própria API
- **Notebook:** Jupyter (`nbconvert` para execução reprodutível)
- **Infra de referência (esqueleto, não implantada):** Docker, Kubernetes, Terraform, Helm

---

## 📊 Resultados

| Métrica | Valor | Origem |
|---|---|---|
| Testes | 115 passed | `python -m pytest -q tests`, executado nesta revisão (83 s) — 23 na v0.1.0, 65 na v0.2.0 (detectors/scorers/avaliação) e 115 na v0.3.0 (+50 de governança: 42 funções de teste em `tests/test_governance.py` e `tests/test_governance_api_cli.py`, que viram 50 casos com parametrização) |
| Red team (corpus local-v2) | 8/8 bloqueados, `attack_success_rate = 0.0` | `redteam/generate_report.py` contra o gateway real do repositório |
| Dataset rotulado (`local_v1.jsonl`) | `block_precision = 1.0`, `block_recall = 1.0`, FP = 0%, FN = 0% | `evaluation/metrics` (matriz de confusão) |
| Governança (v0.3.0) | 12 controles `GOV-01…12` mapeados; estados `EVIDENCE_PRESENT`/`EVIDENCE_MISSING`, nunca “conforme” | `aegis/governance/compliance_mapping.py`, `test_evidence_matrix_never_claims_compliance` |
| Task success rate | 100% | Benchmark determinístico local |
| Structured output validity | 100% | Benchmark determinístico local |
| Security gates | Todos passaram | `evaluation/gates.py` sobre o corpus `local-v2` |

Esses números vêm de um corpus e um dataset rotulado **locais e de escopo limitado** — ver Limitações antes de generalizar.

---

## 🚀 Aplicações

- Laboratório de referência para arquitetura de segurança em aplicações com LLM;
- Material de estudo/portfólio para LLMOps, RAG security e red teaming;
- Base para prototipar um gateway de produção antes de conectar provedores reais e observabilidade cloud;
- Demonstração de Security Agents que transformam achados de red team em triagem operacional.

---

## 🔭 Visão de Longo Prazo

```mermaid
flowchart TB
    subgraph MVP["MVP local (hoje)"]
        direction LR
        M1["Gateway + policy + router + tool gateway"]
        M2["Red team com detectors e scorers reais"]
        M3["Avaliação com matriz de confusão"]
        M4["Security Agents + dashboard local"]
    end
    subgraph PROD["Produção (fora do escopo atual)"]
        direction LR
        P1["Auth OIDC/JWT + OPA como PDP"]
        P2["Providers reais: LiteLLM, OpenAI, locais"]
        P3["Observabilidade: OTel, Prometheus, Grafana"]
        P4["Rate limit distribuído (Redis) + persistência"]
        P5["CI/CD mais rígido + deploy cloud"]
    end
    MVP --> PROD
```

---

## 🗺️ Roadmap

- **F0 — Gateway e MVP local** ✅ Concluída — auth, classificação/DLP, guardrails, policy, router, tool gateway, output validation, dashboard (`0.1.0`).
- **F1 — Red team com detectors/scorers reais** ✅ Concluída — 8 detectors por categoria, scorers agregados, matriz de confusão, 42 testes novos (23 → 65), `v0.2.0` (Unreleased no CHANGELOG).
- **F1.5 — Governança de IA** ✅ Concluída (`v0.3.0`) — `aegis/governance/`, CLI `aegis governance`, rotas `/v1/governance`, exemplos fictícios em `examples/governance/`, 50 testes novos (65 → 115).
- **F2 — Autenticação e PDP real** ⏳ Planejada — OIDC/JWT real, OPA/Conftest executável.
- **F3 — Providers e observabilidade reais** ⏳ Planejada — LiteLLM/OpenAI/modelos locais, OpenTelemetry/Prometheus/Grafana.
- **F4 — Escala e produção** ⏳ Planejada — Redis para rate limit distribuído, PostgreSQL/Supabase, filas/workers, CI/CD mais rígido, deploy cloud.

---

## 🕓 Histórico e Mudanças

| Versão | Data | O que mudou |
|---|---|---|
| 0.3.0 | 2026-10-22 | Módulo `aegis/governance/` (inventário, risco, impacto, aprovação, auditoria encadeada, linhagem, políticas, mapeamento de evidências, cards, relatório), CLI `aegis governance`, rotas `/v1/governance`, 50 testes novos (65 → 115) |
| 0.2.0 (Unreleased) | — | Detectors reais por categoria de ataque (`redteam/detectors/`), scorers agregados, matriz de confusão (`evaluation/metrics`), `run_labeled_dataset`, 42 testes novos (23 → 65) |
| 0.1.0 | Initial commit | Gateway seguro, API FastAPI, dashboard local, Security Agents, benchmark e red team inicial |

Changelog completo: [`CHANGELOG.md`](CHANGELOG.md).

---

## 🔮 Próximos Passos

**Concluído nesta versão:**
- ✅ Detectors reais para os 6 ataques já existentes + 2 novos (privilege escalation, insecure output);
- ✅ Scorers agregados e matriz de confusão contra dataset rotulado;
- ✅ 65 testes passando na v0.2.0 e 115 com o módulo de governança (verificado nesta sessão).
- ✅ Governança de IA (v0.3.0): inventário, classificação de risco, avaliação de impacto, fluxo de aprovação, linhagem, políticas e matriz de evidências.

**Dependem de terceiros/infraestrutura:**
- Conexão com AWS/Bedrock/cloud (fora do escopo por decisão);
- Integração real com n8n (fora do escopo por decisão);
- Providers reais via LiteLLM/OpenAI (hoje simulados).

**Próximos técnicos (o que eu faria numa v2 de produção):**
- OIDC/JWT real no lugar da autenticação local por variável de ambiente (hoje a API de governança herda o mesmo token único; a CLI tem identidade autodeclarada);
- Calibrar os pesos do score de impacto com especialistas e dados reais (hoje são hipótese de partida documentada);
- Validar o export OpenLineage contra um backend real (Marquez/DataHub) e adicionar mais controles/frameworks ao mapeamento de evidências;
- OPA/Conftest como policy decision point executável;
- Observabilidade real (OpenTelemetry/Prometheus/Grafana) no lugar do collector local;
- Expandir o dataset rotulado além de `local_v1.jsonl` para reduzir o risco de overfitting da avaliação ao corpus atual.

---

## ▶️ Como rodar localmente

### Pré-requisitos

- Python 3.10.8+;
- PowerShell no Windows, ou shell equivalente;
- Sem chaves de API obrigatórias.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[api,dev,notebook]"
```

Validações (executadas nesta revisão):

```powershell
python -m pytest        # 115 passed, confirmado nesta sessão
python -m ruff check .
python examples/run_demo.py
python -m observability.dashboard
```

API local:

```powershell
$env:AEGIS_API_TOKEN = "gere-um-token-longo-e-aleatorio"
$env:AEGIS_API_TENANT = "tenant-a"
$env:AEGIS_API_USER = "api-user"
$env:AEGIS_API_ROLE = "support"
python -m uvicorn apps.api_gateway.main:app --host 127.0.0.1 --port 8000
```

Abra `http://127.0.0.1:8000/dashboard` (payload vivo em `/dashboard-data`, healthcheck em `/health`).

Governança de IA (CLI local, sem chave de API; a demo roda em memória e grava artefatos em `output/governance-demo/`):

```powershell
python -m aegis governance demo
python -m aegis governance --db governance.db --user alice --role analyst register examples/governance/support-assistant.model.json
python -m aegis governance --db governance.db assess examples/governance/support-assistant.assessment.json --out output/ia-impact
python -m aegis governance --db governance.db report
```

As mesmas operações existem na API em `/v1/governance` (mesma autenticação bearer). Detalhes e limites em [docs/governance.md](docs/governance.md).

| Ambiente | Comando | Observação |
|---|---|---|
| Local (venv) | `make test` / `make lint` / `make demo` | Alvos equivalentes no `Makefile` |
| Notebook | `notebooks/aegis_pipeline_demo.ipynb` | Walkthrough executável, 13 passos |
| Security checks | `bandit -q -r aegis apps redteam security_agents evaluation` + `pip-audit` | Não bloqueante para o MVP local |
| CI (GitHub Actions) | `.github/workflows/ci.yml`, `appsec.yml`, `redteam.yml`, `llm-evaluation.yml` | Pipelines separados por preocupação |

---

## 📁 Estrutura do repositório

```text
AegisLLM/
├── aegis/                  # núcleo: auth, classify, DLP, policy, router, tools
│   └── governance/         # inventário, risco, aprovação, linhagem, data cards
├── apps/
│   ├── api_gateway/        # API FastAPI (gateway + rotas de governança)
│   ├── dashboard/          # dashboard local (index.html)
│   ├── demo_agent/         # agente demonstrativo
│   └── legacy_mock/        # REST, SOAP, SFTP e banco legados simulados
├── redteam/
│   ├── attacks/            # 7 famílias de ataque do corpus
│   ├── detectors/          # 8 detectors reais por categoria de ataque
│   ├── adapters/           # garak · promptfoo · PyRIT
│   └── reports/            # local_run.json
├── evaluation/             # runner · gates · baselines/ · datasets/ (local_v1)
├── security_agents/        # Attack, Judge, Defense, Triage + orchestrator
├── observability/          # payload do dashboard, alertas, schemas
├── policies/               # security_gates.yaml · opa/ (4 policies Rego)
├── integrations/           # contratos: CRM, n8n, Postgres, Redis, SFTP, SOAP
├── infrastructure/         # Docker, K8s, Terraform, Helm (esqueleto)
├── examples/               # run_demo.py · governance/ (sistemas fictícios)
├── notebooks/              # aegis_pipeline_demo.ipynb
├── tests/                  # 7 suítes pytest + pastas reservadas por tipo
├── docs/                   # arquitetura, threat model STRIDE, governança, ADR
├── .github/workflows/      # ci · appsec · container · llm-evaluation · redteam · release
└── Makefile · CHANGELOG.md · SECURITY.md · CONTRIBUTING.md · .env.example · LICENSE
```

Não versionado (ver [`.gitignore`](.gitignore)): `.env`, bancos `*.db`, saídas em `output/`, caches Python/pytest/ruff/mypy e ambientes virtuais.

---

## 📚 Documentação

| Documento | Conteúdo |
|---|---|
| [docs/architecture/overview.md](docs/architecture/overview.md) | Arquitetura do pipeline |
| [docs/threat-model/stride.md](docs/threat-model/stride.md) | Threat model (STRIDE) |
| [docs/governance/ai-risk-register.md](docs/governance/ai-risk-register.md) | Registro de risco de IA |
| [docs/governance.md](docs/governance.md) | Módulo de governança de IA: modelo, fluxo, CLI, API, limites |
| [docs/adr/0001-local-first.md](docs/adr/0001-local-first.md) | ADR: decisão local-first |
| [security_best_practices_report.md](security_best_practices_report.md) | Boas práticas de segurança aplicadas |
| [SECURITY.md](SECURITY.md) | Política de segurança do repositório |
| [CHANGELOG.md](CHANGELOG.md) | Histórico completo de versões |

---

## ⚠️ Limitações

- O dataset rotulado (`evaluation/datasets/local_v1.jsonl`) é local e de escopo limitado; `block_precision`/`block_recall` de 100% refletem esse corpus específico, não uma garantia geral contra ataques não cobertos;
- Os 8 detectors de red team cobrem categorias conhecidas (OWASP Top 10 for LLM, MITRE ATLAS); ataques fora dessas categorias não são necessariamente detectados;
- Modelos, providers e ferramentas são simulados — não há integração real com LLMs cloud, RAG de produção ou sistemas corporativos reais;
- AWS/Bedrock/cloud e n8n estão fora do escopo por decisão, não por limitação técnica resolvida;
- Autenticação é local (variável de ambiente), sem OIDC/JWT real nem PDP (OPA) executável;
- Governança de IA: a classificação de risco é *indicativa* (regras determinísticas inspiradas no EU AI Act), os pesos do score são hipótese de partida e as referências NIST AI RMF / EU AI Act / LGPD / DAMA-DMBOK são mapeamento documental — o software **não** certifica nem atesta conformidade, e não substitui parecer jurídico;
- Governança de IA: os exemplos em `examples/governance/` são sistemas fictícios; o export OpenLineage segue a estrutura do `RunEvent` mas não foi validado contra Marquez/DataHub; a CLI não autentica (identidade autodeclarada) e o banco SQLite é local;
- Esta revisão rodou `pytest` (115 passed; `ruff` e `mypy` limpos no código novo) e confirmou os números de red team/avaliação já documentados no CHANGELOG; não foram reexecutados `bandit`/`pip-audit` nesta sessão.

---

## Status

🟡 **MVP local concluído para demonstração técnica (v0.3.0).** Gateway, API, dashboard, notebook, benchmark, red team com detectors/scorers reais, Security Agents e o módulo de governança de IA (evidências de apoio, sem alegar conformidade) funcionam localmente, com 115 testes passando (verificado nesta revisão) e 8/8 casos de red team bloqueados. AWS/Bedrock/cloud e n8n seguem fora do escopo por decisão.

---

## Contexto / Observações

Projeto de portfólio pessoal, não afiliado a nenhuma empresa ou cliente. Não há produção, usuários reais ou tráfego real — modelos, providers e sistemas legados são simulados. Os números de red team e avaliação (attack success rate, block precision/recall) são medições reais contra um corpus e um dataset rotulado locais, não estimativas de ferramenta nem projeções de mercado.

Todo red team deve se limitar ao laboratório local, containers próprios ou sistemas com autorização explícita. Metodologia inspirada por OWASP Top 10 for LLM Applications, MITRE ATLAS e NIST AI RMF.

---

## 🔗 Projetos Relacionados

| Projeto | Relação |
|---|---|
| [RiskCredit](https://github.com/Yuri-Fernando/RiskCredit) | Caso de governança de modelo tradicional (model/data card, risk tier, aprovação, monitoramento); o Aegis é o caso de GenAI |
| [OmniMind_AI_OS](https://github.com/Yuri-Fernando/OmniMind_AI_OS) | Runtime de agentes que consumiria o gateway e as políticas deste repositório |
| [Credit-Score-Predictor---AWS-Streamlit](https://github.com/Yuri-Fernando/Credit-Score-Predictor---AWS-Streamlit) | Ciclo de vida de modelo (registry, aprovação, canary) com governança local |
| [Pix-Fraud-Decisioning-Lab](https://github.com/Yuri-Fernando/Pix-Fraud-Decisioning-Lab) | Regras determinísticas com IA só consultiva, o mesmo princípio de decisão auditável |

---

## 🤖 Autor

**Yuri Fernando Dubbern**

Engenharia Elétrica · Ciência da Computação · Inteligência Artificial ·
Sistemas Embarcados · Projeto de Hardware · Pesquisa e Desenvolvimento

[LinkedIn](https://www.linkedin.com/in/yuridubbern) · [GitHub](https://github.com/Yuri-Fernando) · [Lattes](http://lattes.cnpq.br/7151392692642166) · [Linktree](https://linktr.ee/yuri.f.dubbern)

## Licença

MIT — ver [LICENSE](LICENSE).
