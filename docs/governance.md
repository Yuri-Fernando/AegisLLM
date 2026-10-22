# Governança de IA no AegisLLM (v0.3.0)

O pacote `aegis/governance/` transforma o gateway em um *plano de controle* para sistemas de IA: cada sistema
tem dono, finalidade, classe de risco, avaliação de impacto documentada, aprovação humana rastreável e
evidências mapeadas para controles. Tudo é local-first (SQLite + biblioteca padrão), sem chamadas externas.

> **O que isto NÃO é.** O módulo produz *evidências de apoio à governança*. Não certifica, não atesta e não
> declara conformidade com NIST AI RMF, EU AI Act, LGPD ou DAMA-DMBOK, e não substitui parecer jurídico. A
> classificação de risco é indicativa e a decisão final é de pessoas responsáveis.

## Fluxo

```text
AI System / Model
   -> Inventário (model_inventory)
   -> Classificação de risco por regras (risk_classification)
   -> Avaliação de impacto, score 0-100 (impact_assessment)  -> AI_IMPACT_ASSESSMENT.md/.json
   -> Linhagem de dados e modelo (data_lineage)               -> eventos OpenLineage
   -> Políticas (policy_registry)                              -> gate BLOCKER/WARNING
   -> Aprovação humana (approval_workflow) + trilha de auditoria encadeada (audit_trail)
   -> Matriz de evidências por controle (compliance_mapping), model/data cards, relatório
```

## Módulos

| Módulo | Responsabilidade |
|---|---|
| `model_inventory` | Registro (`model_id`, `owner`, `business_owner`, `technical_owner`, `purpose`, `model_type`, `provider`, `version`, `dataset`, `personal_data`, `risk_level`, `deployment_status`, `approval_status`, `last_review`, `next_review`). Intervalo de revisão por risco: LOW 365 d, LIMITED 180 d, HIGH 90 d. |
| `risk_classification` | Regras determinísticas e explicáveis → `LOW`, `LIMITED`, `HIGH`, `PROHIBITED`. Cada resultado traz os `rule_id` acionados. |
| `impact_assessment` | Questionário → score 0-100 → classe → decisão `APPROVE` / `RESTRICTED` / `HUMAN_REVIEW_REQUIRED` / `REJECT`. Classe final = máximo entre a regra e a faixa do score (regra de alto risco nunca é diluída). Hash estável da avaliação (não inclui o instante). |
| `approval_workflow` | Estados `NOT_SUBMITTED → SUBMITTED → IN_REVIEW → APPROVED / RESTRICTED_APPROVED / REJECTED`, depois `REVOKED` / `EXPIRED`. Só o papel `admin` decide; quem submete não revisa nem aprova; a aprovação vale para **um** hash de avaliação e é revogada se a avaliação mudar; expira conforme o risco; `PROHIBITED`/`REJECT` nunca é submetido nem aprovado. |
| `audit_trail` | Tabela append-only (triggers bloqueiam `UPDATE`/`DELETE`) com hash encadeado (reusa `aegis.audit.evidence_hash`); `verify_chain()` detecta adulteração. |
| `policy_registry` | 7 políticas padrão (responsáveis, avaliação presente, PROHIBITED fora de staging/produção, alto risco com supervisão humana, dados pessoais com linhagem, produção com aprovação vigente, revisão em dia). Extensível. |
| `data_lineage` | Grafo sem ciclos dataset → feature_set → training_dataset → model → endpoint; export no formato de `RunEvent` do OpenLineage. |
| `compliance_mapping` | 12 controles `GOV-01…12` com referências indicativas a NIST AI RMF, EU AI Act, LGPD e DAMA-DMBOK. Estados possíveis: `EVIDENCE_PRESENT` / `EVIDENCE_MISSING` — nunca "conforme". Controles que dependem de pessoas (red team, equidade, transparência, fornecedores) exigem atestação (`attest`). |
| `model_cards`, `data_cards` | Documentos gerados do inventário; o que não foi informado aparece como "Não informado" (métricas nunca são estimadas). |
| `governance_report` | Visão consolidada: classes, aprovações, revisões vencidas, aprovações perto do vencimento, alertas críticos, integridade da trilha. |
| `service` | Fachada (`GovernanceService`) usada pela CLI e pela API. |

### Pesos do score (hipótese de partida)

Fatores 0-3: dano potencial 20, sensibilidade dos dados 12, população afetada 10, viés 12, privacidade 12,
segurança 12, explicabilidade 6. Sinalizadores: decisão automatizada 6, ausência de supervisão humana 6,
modelo de terceiros 4. Total 100. Faixas: `< 25` LOW, `25-49` LIMITED, `>= 50` HIGH; `RESTRICTED` quando
LIMITED com score `>= 35`. **São pesos de partida a calibrar com especialistas, não resultado medido.**

## CLI

```powershell
python -m aegis governance demo                                  # exemplos fictícios -> output/governance-demo/
python -m aegis governance --db governance.db register <model.json>
python -m aegis governance --db governance.db assess <assessment.json> --out <dir>
python -m aegis governance --db governance.db --user alice --role analyst submit <model_id>
python -m aegis governance --db governance.db --user bob --role admin review <model_id>
python -m aegis governance --db governance.db --user bob --role admin approve <model_id> --reason "..."
python -m aegis governance --db governance.db verify|gate|evidence|card <model_id>
python -m aegis governance --db governance.db lineage <model_id> [grafo.json]
python -m aegis governance --db governance.db attest <model_id> GOV-09
python -m aegis governance --db governance.db report
```

A identidade da CLI (`--tenant/--user/--role`) é **autodeclarada**: é uma ferramenta de laboratório local.

## API (`/v1/governance`, bearer do gateway)

`GET/POST /models`, `GET /models/{id}`, `POST|GET /models/{id}/assessment`,
`POST /models/{id}/submit|review|approve|reject|revoke`, `GET /models/{id}/verification|policy-gate|evidence`,
`GET /report`. Erros: 404 (inexistente), 403 (papel/segregação), 409 (transição inválida ou aprovação obsoleta),
422 (validação/regra de governança). O banco é `AEGIS_GOVERNANCE_DB` (padrão `:memory:`). A API usa um único
token → uma identidade por instância; o fluxo submeter/aprovar exige duas identidades (duas instâncias
apontando para o mesmo arquivo SQLite, como nos testes).

## Exemplos

`examples/governance/` contém três sistemas **fictícios**: `support-assistant` (LIMITED, termina em
`RESTRICTED_APPROVED`), `credit-risk-scorer` (HIGH, `HUMAN_REVIEW_REQUIRED`, com linhagem) e
`workplace-emotion-monitor` (PROHIBITED, submissão bloqueada), além de um data card de exemplo.

## Limitações conhecidas

- Referências a artigos/categorias das normas são indicativas e não foram conferidas por consulta automatizada
  ao texto oficial; confira a versão vigente antes de qualquer uso formal.
- Pesos do score e intervalos de revisão são hipóteses documentadas, não calibrados.
- Sem autenticação real na CLI; a API reutiliza o token único do gateway (sem OIDC/JWT).
- Linhagem: não validada contra Marquez/DataHub; sem captura automática de pipelines reais.
- SQLite local, sem controle de concorrência além de um lock em processo.
- Nada foi testado contra casos reais de uma organização; os testes usam sistemas fictícios.
