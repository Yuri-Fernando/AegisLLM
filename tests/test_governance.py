"""Testes do módulo de governança de IA (`aegis.governance`)."""
import json
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from aegis.auth import Principal
from aegis.governance import (
    AssessmentInput,
    AuditTrail,
    DataCard,
    GovernanceError,
    GovernanceService,
    InvalidTransitionError,
    LineageGraph,
    LineageNode,
    ModelInventory,
    ModelRecord,
    NotFoundError,
    PermissionDeniedError,
    Policy,
    PolicyRegistry,
    RiskLevel,
    StaleApprovalError,
    SystemProfile,
    classify,
)
from aegis.governance.compliance_mapping import (
    CONTROLS,
    EVIDENCE_MISSING,
    EVIDENCE_PRESENT,
    FRAMEWORKS,
    coverage,
    render_markdown,
)
from aegis.governance.impact_assessment import assess, write_artifacts

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "governance"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
ALICE = Principal("t", "alice", "analyst")
BOB = Principal("t", "bob", "admin")
CAROL = Principal("t", "carol", "admin")


def record(model_id="m1", **overrides):
    base = dict(model_id=model_id, owner="Time A", business_owner="Negócio", technical_owner="Plataforma",
                purpose="Finalidade de teste", model_type="LLM", provider="local", version="1.0",
                dataset="ds-1", personal_data=False)
    base.update(overrides)
    return ModelRecord(**base)


def inp(system_id="m1", profile=None, **ratings):
    return AssessmentInput(system_id=system_id, purpose="Finalidade de teste", profile=profile or SystemProfile(),
                           **ratings)


@pytest.fixture
def service():
    return GovernanceService(":memory:")


def prepared(service, model_id="m1", profile=None, **ratings):
    service.register_model(ALICE, record(model_id))
    return service.assess(ALICE, inp(model_id, profile, **ratings))


# ---------------------------------------------------------------------------- inventário
def test_inventory_crud_and_validation():
    inventory = ModelInventory(sqlite3.connect(":memory:"))
    created = inventory.register(record())
    assert inventory.get("m1") == created
    with pytest.raises(ValueError):
        inventory.register(record())
    updated = inventory.update("m1", deployment_status="staging", personal_data=True)
    assert updated.deployment_status == "staging" and inventory.get("m1").personal_data is True
    with pytest.raises(ValueError):
        inventory.update("m1", model_id="outro")
    with pytest.raises(ValueError):
        inventory.update("m1", risk_level="CRITICAL")
    inventory.register(record("m2", risk_level="HIGH"))
    assert [r.model_id for r in inventory.list_models(risk_level="HIGH")] == ["m2"]
    inventory.remove("m1")
    with pytest.raises(NotFoundError):
        inventory.get("m1")


def test_inventory_rejects_blank_fields_and_bad_ids():
    with pytest.raises(ValueError):
        record(owner="  ")
    with pytest.raises(ValueError):
        record("../etc/passwd")
    with pytest.raises(ValueError):
        ModelRecord.from_dict({**record().to_dict(), "extra": 1})


def test_overdue_reviews_follow_risk_based_interval():
    inventory = ModelInventory(sqlite3.connect(":memory:"))
    inventory.register(record("never-reviewed"))
    inventory.register(record("ok", risk_level="HIGH"))
    inventory.mark_reviewed("ok", now=T0)
    assert inventory.get("ok").next_review == (T0 + timedelta(days=90)).isoformat()
    overdue = {r.model_id for r in inventory.overdue_reviews(now=T0 + timedelta(days=91))}
    assert overdue == {"never-reviewed", "ok"}
    assert {r.model_id for r in inventory.overdue_reviews(now=T0 + timedelta(days=30))} == {"never-reviewed"}


# ---------------------------------------------------------------------------- classificação
@pytest.mark.parametrize("profile,expected", [
    (SystemProfile(), RiskLevel.LOW),
    (SystemProfile(domain="customer_support", interacts_with_people=True), RiskLevel.LIMITED),
    (SystemProfile(personal_data=True), RiskLevel.LIMITED),
    (SystemProfile(domain="credit_scoring"), RiskLevel.HIGH),
    (SystemProfile(automated_decision=True, legal_or_similar_effect=True), RiskLevel.HIGH),
    (SystemProfile(prohibited_practices=("social_scoring",)), RiskLevel.PROHIBITED),
])
def test_classification_levels(profile, expected):
    result = classify(profile)
    assert result.level is expected
    assert result.reasons, "toda classificação precisa ser explicável"


def test_prohibited_dominates_other_rules_and_unknown_practice_fails():
    result = classify(SystemProfile(domain="credit_scoring", prohibited_practices=("social_scoring",)))
    assert result.level is RiskLevel.PROHIBITED
    assert {h.level for h in result.hits} >= {RiskLevel.PROHIBITED, RiskLevel.HIGH}
    with pytest.raises(ValueError):
        SystemProfile(prohibited_practices=("inventada",))


# ---------------------------------------------------------------------------- avaliação de impacto
def test_assessment_extremes_and_decisions():
    zero = assess(inp(profile=SystemProfile()))
    assert (zero.score, zero.level, zero.decision) == (0, RiskLevel.LOW, "APPROVE")
    worst_profile = SystemProfile(automated_decision=True, human_oversight=False, third_party_model=True)
    worst = assess(inp(profile=worst_profile, potential_harm=3, data_sensitivity=3, affected_population=3,
                       bias_risk=3, privacy_risk=3, security_risk=3, explainability_requirement=3))
    assert worst.score == 100 and worst.level is RiskLevel.HIGH and worst.decision == "HUMAN_REVIEW_REQUIRED"


def test_high_risk_rule_is_not_diluted_by_a_low_score():
    result = assess(inp(profile=SystemProfile(domain="credit_scoring")))
    assert result.score < 25
    assert result.level is RiskLevel.HIGH and result.decision == "HUMAN_REVIEW_REQUIRED"


def test_prohibited_is_rejected_and_limited_with_high_score_is_restricted():
    rejected = assess(inp(profile=SystemProfile(prohibited_practices=("social_scoring",))))
    assert rejected.level is RiskLevel.PROHIBITED and rejected.decision == "REJECT"
    restricted = assess(inp(profile=SystemProfile(personal_data=True), potential_harm=2, data_sensitivity=2,
                            bias_risk=2, privacy_risk=2, security_risk=1))
    assert restricted.level is RiskLevel.LIMITED and 35 <= restricted.score < 50
    assert restricted.decision == "RESTRICTED"


def test_assessment_hash_is_deterministic_and_input_sensitive():
    a = assess(inp(bias_risk=1), now=T0)
    b = assess(inp(bias_risk=1), now=T0 + timedelta(days=5))
    assert a.assessment_hash == b.assessment_hash  # o instante não entra no hash
    assert assess(inp(bias_risk=2)).assessment_hash != a.assessment_hash


@pytest.mark.parametrize("bad", [{"bias_risk": 4}, {"bias_risk": -1}, {"bias_risk": True}, {"bias_risk": "2"}])
def test_assessment_rejects_invalid_ratings(bad):
    with pytest.raises(ValueError):
        inp(**bad)


def test_assessment_artifacts_are_written(tmp_path):
    result = assess(inp(profile=SystemProfile(domain="credit_scoring"), potential_harm=3))
    md, js = write_artifacts(result, tmp_path / "out")
    text = md.read_text(encoding="utf-8")
    assert "Risk score" in text and "Classification: **HIGH**" in text and "Decision: **HUMAN_REVIEW_REQUIRED**" in text
    data = json.loads(js.read_text(encoding="utf-8"))
    assert data["level"] == "HIGH" and data["assessment_hash"] == result.assessment_hash


# ---------------------------------------------------------------------------- fluxo de aprovação
def run_to_approval(service, model_id="m1", now=T0):
    service.submit(ALICE, model_id)
    service.start_review(BOB, model_id)
    return service.approve(BOB, model_id, "revisado", now=now)


def test_happy_path_updates_inventory_and_audit(service):
    prepared(service, profile=SystemProfile(domain="credit_scoring"))
    approved = run_to_approval(service)
    assert approved["status"] == "APPROVED"
    stored = service.inventory.get("m1")
    assert stored.approval_status == "APPROVED" and stored.risk_level == "HIGH" and stored.last_review
    actions = [e["action"] for e in service.audit.events("m1")]
    assert actions == ["MODEL_REGISTERED", "ASSESSED", "SUBMITTED", "REVIEW_STARTED", "APPROVED"]
    assert service.audit.verify_chain()
    assert service.verify_approval("m1", now=T0).valid


def test_restricted_assessment_yields_restricted_approval(service):
    prepared(service, profile=SystemProfile(personal_data=True), potential_harm=2, data_sensitivity=2,
             bias_risk=2, privacy_risk=2, security_risk=1)
    assert run_to_approval(service)["status"] == "RESTRICTED_APPROVED"


def test_separation_of_duties_and_roles(service):
    prepared(service)
    service.submit(BOB, "m1")  # bob submete
    with pytest.raises(PermissionDeniedError):
        service.start_review(BOB, "m1")  # e não pode revisar a própria submissão
    service.start_review(CAROL, "m1")
    with pytest.raises(PermissionDeniedError):
        service.approve(BOB, "m1", "ok")
    with pytest.raises(PermissionDeniedError):
        service.approve(Principal("t", "dave", "support"), "m1", "ok")  # papel sem poder de decisão
    assert service.workflow.get("m1")["status"] == "IN_REVIEW"


def test_invalid_transitions_are_rejected(service):
    prepared(service)
    service.submit(ALICE, "m1")
    with pytest.raises(InvalidTransitionError):
        service.approve(BOB, "m1", "ok")  # falta a etapa de revisão
    with pytest.raises(InvalidTransitionError):
        service.submit(ALICE, "m1")  # já submetido
    with pytest.raises(InvalidTransitionError):
        service.revoke(BOB, "m1", "x")  # ainda não aprovado
    service.start_review(BOB, "m1")
    service.reject(BOB, "m1", "falta evidência")
    with pytest.raises(InvalidTransitionError):
        service.approve(BOB, "m1", "ok")  # rejeitado é estado final até nova submissão
    service.submit(ALICE, "m1")  # ressubmissão é permitida
    assert service.workflow.get("m1")["status"] == "SUBMITTED"


def test_decisions_require_a_reason(service):
    prepared(service)
    service.submit(ALICE, "m1")
    service.start_review(BOB, "m1")
    with pytest.raises(GovernanceError):
        service.approve(BOB, "m1", "   ")
    with pytest.raises(GovernanceError):
        service.reject(BOB, "m1", "")


def test_approval_is_stale_if_assessment_changes_before_decision(service):
    prepared(service)
    service.submit(ALICE, "m1")
    service.start_review(BOB, "m1")
    service.assess(ALICE, inp(bias_risk=3))  # avaliação editada depois da submissão
    with pytest.raises(StaleApprovalError):
        service.approve(BOB, "m1", "ok")
    assert service.workflow.get("m1")["status"] == "IN_REVIEW"
    assert "APPROVE_STALE" in [e["action"] for e in service.audit.events("m1")]


def test_approval_is_revoked_when_assessment_is_edited_afterwards(service):
    prepared(service)
    run_to_approval(service)
    service.assess(ALICE, inp(privacy_risk=3))
    status = service.workflow.get("m1")["status"]
    assert status == "REVOKED" and service.inventory.get("m1").approval_status == "REVOKED"
    assert "REVOKED_ASSESSMENT_CHANGED" in [e["action"] for e in service.audit.events("m1")]
    assert not service.verify_approval("m1").valid


def test_approval_expires(service):
    prepared(service, profile=SystemProfile(domain="credit_scoring"))
    run_to_approval(service, now=T0)  # HIGH: validade de 90 dias
    assert service.verify_approval("m1", now=T0 + timedelta(days=89), enforce=False).valid
    late = service.verify_approval("m1", now=T0 + timedelta(days=91))
    assert (late.valid, late.code, late.status) == (False, "EXPIRED", "EXPIRED")
    service.submit(ALICE, "m1")  # EXPIRED -> SUBMITTED


def test_prohibited_cannot_be_submitted_or_approved(service):
    result = prepared(service, profile=SystemProfile(prohibited_practices=("social_scoring",)))
    assert result.level is RiskLevel.PROHIBITED
    with pytest.raises(GovernanceError):
        service.submit(ALICE, "m1")
    assert "SUBMIT_BLOCKED" in [e["action"] for e in service.audit.events("m1")]
    assert service.inventory.get("m1").approval_status == "NOT_SUBMITTED"
    # defesa em profundidade: mesmo com a tabela adulterada, a aprovação continua negada
    service.connection.execute(
        "INSERT INTO gov_approvals VALUES ('m1', ?, 'IN_REVIEW', 't/alice', NULL, NULL, NULL, NULL, 'APPROVE', 'LOW')",
        (result.assessment_hash,))
    service.connection.execute("UPDATE gov_approvals SET assessment_level = 'PROHIBITED' WHERE model_id = 'm1'")
    with pytest.raises(GovernanceError, match="PROHIBITED"):
        service.approve(BOB, "m1", "tentativa")


def test_submit_requires_registered_model_and_assessment(service):
    with pytest.raises(NotFoundError):
        service.submit(ALICE, "ghost")
    service.register_model(ALICE, record())
    with pytest.raises(NotFoundError):
        service.submit(ALICE, "m1")  # sem avaliação


# ---------------------------------------------------------------------------- auditoria
def test_audit_trail_is_append_only_and_tamper_evident():
    connection = sqlite3.connect(":memory:")
    audit = AuditTrail(connection)
    for i in range(3):
        audit.append("t/alice", f"ACTION_{i}", "m1", {"i": i})
    assert audit.verify_chain()
    with pytest.raises(sqlite3.DatabaseError):
        connection.execute("UPDATE gov_audit SET actor = 'x' WHERE seq = 1")
    with pytest.raises(sqlite3.DatabaseError):
        connection.execute("DELETE FROM gov_audit WHERE seq = 2")
    # quem contorna o trigger é detectado pela cadeia de hashes
    connection.execute("DROP TRIGGER gov_audit_no_update")
    connection.execute("UPDATE gov_audit SET actor = 'intruso' WHERE seq = 2")
    assert not audit.verify_chain()


# ---------------------------------------------------------------------------- políticas
def test_policy_gate_blocks_until_requirements_are_met(service):
    service.register_model(ALICE, record(owner="TBD", deployment_status="production"))
    service.assess(ALICE, inp(profile=SystemProfile(personal_data=True)))
    gate = service.policy_gate("m1")
    failed = {c.policy_id for c in gate["blockers"]}
    assert not gate["passed"] and {"POL-001", "POL-006"} <= failed
    assert "POL-005" in {c.policy_id for c in gate["warnings"]}  # dados pessoais sem linhagem
    service.inventory.update("m1", owner="Time A")
    run_to_approval(service)
    graph = LineageGraph()
    graph.add_node(LineageNode("ds-1", "dataset"))
    service.set_lineage(ALICE, "m1", graph)
    assert service.policy_gate("m1", now=T0)["passed"]


def test_prohibited_in_production_is_flagged_and_custom_policies_work(service):
    service.register_model(ALICE, record(deployment_status="production"))
    service.assess(ALICE, inp(profile=SystemProfile(prohibited_practices=("social_scoring",))))
    assert "POL-003" in {c.policy_id for c in service.policy_gate("m1")["blockers"]}
    registry = PolicyRegistry()
    registry.register(Policy("POL-X", "sempre falha", "BLOCKER", ("PROHIBITED",), (), lambda ctx: (False, "x")))
    with pytest.raises(ValueError):
        registry.register(Policy("POL-X", "dup", "BLOCKER", (), (), lambda ctx: (True, "")))
    with pytest.raises(ValueError):
        registry.register(Policy("POL-Y", "sev", "FATAL", (), (), lambda ctx: (True, "")))
    assert "POL-X" in {c.policy_id for c in registry.gate(service.context("m1"))["blockers"]}


def test_high_risk_requires_declared_human_oversight(service):
    service.register_model(ALICE, record())
    service.assess(ALICE, inp(profile=SystemProfile(domain="credit_scoring", human_oversight=False)))
    assert "POL-004" in {c.policy_id for c in service.policy_gate("m1")["blockers"]}


# ---------------------------------------------------------------------------- linhagem
def build_graph():
    graph = LineageGraph("ns")
    for node_id, kind in [("raw", "dataset"), ("feat", "feature_set"), ("train", "training_dataset"),
                          ("model", "model"), ("api", "endpoint")]:
        graph.add_node(LineageNode(node_id, kind))
    graph.add_edge("raw", "feat", "feature-engineering")
    graph.add_edge("feat", "train", "split")
    graph.add_edge("train", "model", "training")
    graph.add_edge("model", "api", "deploy")
    return graph


def test_lineage_traversal_and_cycle_protection():
    graph = build_graph()
    assert graph.upstream("api") == {"model", "train", "feat", "raw"}
    assert graph.downstream("raw") == {"feat", "train", "model", "api"}
    assert graph.root_datasets("api") == ["raw"]
    with pytest.raises(GovernanceError):
        graph.add_edge("api", "raw", "loop")
    with pytest.raises(GovernanceError):
        graph.add_edge("raw", "raw", "self")
    with pytest.raises(ValueError):
        graph.add_edge("raw", "inexistente", "job")
    with pytest.raises(ValueError):
        LineageNode("x", "table")
    assert LineageGraph.from_dict(graph.to_dict()).to_dict() == graph.to_dict()


def test_openlineage_export_shape_and_determinism():
    graph = build_graph()
    graph.add_node(LineageNode("raw2", "dataset"))
    graph.add_edge("raw2", "feat", "feature-engineering")
    events = graph.to_openlineage_events(event_time="2026-01-01T00:00:00+00:00")
    assert len(events) == 4
    feature_event = next(e for e in events if e["job"]["name"] == "feature-engineering")
    assert [i["name"] for i in feature_event["inputs"]] == ["raw", "raw2"]
    assert [o["name"] for o in feature_event["outputs"]] == ["feat"]
    for event in events:
        assert event["eventType"] == "COMPLETE" and event["job"]["namespace"] == "ns"
        assert {"eventTime", "producer", "schemaURL", "run"} <= event.keys()
        assert str(uuid.UUID(event["run"]["runId"])) == event["run"]["runId"]
    assert events == graph.to_openlineage_events(event_time="2026-01-01T00:00:00+00:00")


# ---------------------------------------------------------------------------- mapeamento de conformidade
FORBIDDEN_CLAIMS = re.compile(r"\b(compliant|certified|compliance achieved|certificado|em conformidade)\b", re.I)


def test_control_catalog_covers_all_frameworks():
    assert len(CONTROLS) == 12 and len({c.control_id for c in CONTROLS}) == 12
    for control in CONTROLS:
        assert set(control.references) == set(FRAMEWORKS)
    # cada framework referencia ao menos 10 controles; lacunas conhecidas ficam vazias, não inventadas
    for framework in FRAMEWORKS:
        assert sum(1 for c in CONTROLS if c.references[framework]) >= 10


def test_evidence_matrix_never_claims_compliance(service):
    prepared(service, profile=SystemProfile(domain="credit_scoring"))
    run_to_approval(service)
    graph = build_graph()
    service.set_lineage(ALICE, "m1", graph)
    for control in ("GOV-09", "GOV-10", "GOV-11", "GOV-12"):
        service.attest(ALICE, "m1", control)
    rows = service.evidence_matrix("m1")
    assert {row["status"] for row in rows} == {EVIDENCE_PRESENT}  # tudo evidenciado ainda NÃO é "conforme"
    text = render_markdown("m1", rows, "HIGH")
    assert FORBIDDEN_CLAIMS.search(text) is None
    assert "não constitui certificação" in text.lower()
    assert coverage(rows) == {"controls": 12, "evidence_present": 12, "evidence_missing": 0}


def test_evidence_is_missing_without_artifacts_or_attestation(service):
    service.register_model(ALICE, record(owner="unassigned"))
    status = {row["control_id"]: row["status"] for row in service.evidence_matrix("m1")}
    assert status["GOV-01"] == EVIDENCE_PRESENT
    for control in ("GOV-02", "GOV-03", "GOV-04", "GOV-05", "GOV-07", "GOV-08", "GOV-09", "GOV-10"):
        assert status[control] == EVIDENCE_MISSING
    with pytest.raises(ValueError):
        service.attest(ALICE, "m1", "GOV-01")  # evidência gerada por software não aceita atestação


# ---------------------------------------------------------------------------- cards e relatório
def test_model_card_does_not_invent_metrics(service):
    prepared(service)
    card = service.model_card("m1").render_markdown()
    assert "Não informado" in card and "nenhuma métrica foi fornecida" in card
    with_metrics = service.model_card("m1", metrics={"auc": 0.81}, limitations=("dados sintéticos",)).render_markdown()
    assert "| auc | 0.81 |" in with_metrics and "dados sintéticos" in with_metrics


def test_data_card_reports_documentation_gaps():
    card = DataCard(dataset_id="ds-1", description="d", owner="o", contains_personal_data=True)
    assert "dados pessoais sem base legal informada" in card.gaps()
    assert "Lacunas de documentação" in card.render_markdown()
    complete = DataCard(dataset_id="ds-2", description="d", owner="o", source="s", retention="1 ano",
                        quality_checks=("nulos",))
    assert complete.gaps() == []
    with pytest.raises(ValueError):
        DataCard(dataset_id="ds-3", description="d", owner="o", contains_sensitive_data=True)


def test_governance_report_summarises_inventory(service):
    prepared(service, "ok-model", profile=SystemProfile(domain="credit_scoring"))
    run_to_approval(service, "ok-model")
    service.register_model(ALICE, record("bad-model", deployment_status="production"))
    service.assess(ALICE, inp("bad-model", SystemProfile(prohibited_practices=("social_scoring",))))
    report = service.report(now=T0)
    assert "Sistemas no inventário: **2**" in report
    assert "**íntegra**" in report
    assert "bad-model: PROHIBITED em ambiente ativo" in report
    assert "| HIGH | 1 |" in report and "| PROHIBITED | 1 |" in report


# ---------------------------------------------------------------------------- exemplos do repositório
def test_shipped_examples_load_and_classify_as_documented():
    expected = {"support-assistant": RiskLevel.LIMITED, "credit-risk-scorer": RiskLevel.HIGH,
                "workplace-emotion-monitor": RiskLevel.PROHIBITED}
    for system_id, level in expected.items():
        ModelRecord.from_dict(json.loads((EXAMPLES / f"{system_id}.model.json").read_text(encoding="utf-8")))
        data = json.loads((EXAMPLES / f"{system_id}.assessment.json").read_text(encoding="utf-8"))
        assert assess(AssessmentInput.from_dict(data)).level is level
    graph = LineageGraph.from_dict(json.loads((EXAMPLES / "credit-risk-scorer.lineage.json").read_text(encoding="utf-8")))
    assert graph.root_datasets("endpoint-credit-v3") == ["raw-credit-2026q3"]
