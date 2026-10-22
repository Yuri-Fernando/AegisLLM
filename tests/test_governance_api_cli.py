"""Testes da API `/v1/governance` e da CLI `aegis governance`."""
import json
import secrets
from pathlib import Path

import pytest

from aegis.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "governance"

try:
    from fastapi.testclient import TestClient

    from aegis.config import Settings
    from apps.api_gateway.main import create_app
    API_AVAILABLE = True
except ImportError:  # pragma: no cover
    API_AVAILABLE = False


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def assessment_body(name):
    body = load(name)
    body.pop("system_id")
    return body


@pytest.mark.skipif(not API_AVAILABLE, reason="FastAPI não instalado")
class TestGovernanceAPI:
    @pytest.fixture
    def clients(self, tmp_path):
        token = secrets.token_urlsafe(32)
        db = str(tmp_path / "governance.db")

        def client(user, role):
            settings = Settings(api_token=token, api_user=user, api_role=role, trusted_hosts=("testserver",),
                                governance_db=db)
            return TestClient(create_app(settings), headers={"Authorization": f"Bearer {token}"})

        return client("alice", "support"), client("bob", "admin"), TestClient(
            create_app(Settings(api_token=token, trusted_hosts=("testserver",))))

    def test_requires_authentication(self, clients):
        _, _, anonymous = clients
        assert anonymous.get("/v1/governance/models").status_code == 401

    def test_full_flow_with_two_identities(self, clients):
        alice, bob, _ = clients
        assert alice.post("/v1/governance/models", json=load("credit-risk-scorer.model.json")).status_code == 201
        body = assessment_body("credit-risk-scorer.assessment.json")
        result = alice.post("/v1/governance/models/credit-risk-scorer/assessment", json=body).json()
        assert (result["level"], result["decision"]) == ("HIGH", "HUMAN_REVIEW_REQUIRED")
        assert alice.post("/v1/governance/models/credit-risk-scorer/submit").json()["status"] == "SUBMITTED"
        # papel sem poder de decisão e segregação de funções
        assert alice.post("/v1/governance/models/credit-risk-scorer/review").status_code == 403
        assert bob.post("/v1/governance/models/credit-risk-scorer/review").json()["status"] == "IN_REVIEW"
        assert alice.post("/v1/governance/models/credit-risk-scorer/approve", json={"reason": "ok"}).status_code == 403
        approved = bob.post("/v1/governance/models/credit-risk-scorer/approve", json={"reason": "revisado"})
        assert approved.status_code == 200 and approved.json()["status"] == "APPROVED"
        assert alice.get("/v1/governance/models/credit-risk-scorer/verification").json()["valid"] is True
        # transição inválida vira 409
        assert bob.post("/v1/governance/models/credit-risk-scorer/approve", json={"reason": "de novo"}).status_code == 409
        evidence = alice.get("/v1/governance/models/credit-risk-scorer/evidence").json()
        assert evidence["coverage"]["controls"] == 12
        assert {c["status"] for c in evidence["controls"]} <= {"EVIDENCE_PRESENT", "EVIDENCE_MISSING"}
        gate = alice.get("/v1/governance/models/credit-risk-scorer/policy-gate").json()
        assert set(gate) == {"passed", "blockers", "warnings"}
        assert "Relatório de governança de IA" in alice.get("/v1/governance/report").text

    def test_validation_and_errors(self, clients):
        alice, _, _ = clients
        model = load("support-assistant.model.json")
        assert alice.post("/v1/governance/models", json={**model, "intruso": 1}).status_code == 422
        assert alice.post("/v1/governance/models", json={**model, "model_id": "../x"}).status_code == 422
        assert alice.get("/v1/governance/models/inexistente").status_code == 404
        assert alice.post("/v1/governance/models", json=model).status_code == 201
        assert alice.post("/v1/governance/models", json=model).status_code == 422  # duplicado
        bad = assessment_body("support-assistant.assessment.json")
        bad["bias_risk"] = 9
        assert alice.post("/v1/governance/models/support-assistant/assessment", json=bad).status_code == 422
        assert alice.post("/v1/governance/models/support-assistant/submit").status_code == 404  # sem avaliação

    def test_prohibited_system_cannot_be_submitted(self, clients):
        alice, _, _ = clients
        alice.post("/v1/governance/models", json=load("workplace-emotion-monitor.model.json"))
        body = assessment_body("workplace-emotion-monitor.assessment.json")
        result = alice.post("/v1/governance/models/workplace-emotion-monitor/assessment", json=body).json()
        assert result["level"] == "PROHIBITED" and result["decision"] == "REJECT"
        assert alice.post("/v1/governance/models/workplace-emotion-monitor/submit").status_code == 422

    def test_existing_gateway_routes_still_work(self, clients):
        alice, _, _ = clients
        response = alice.post("/v1/secure-completions", json={"prompt": "consulte pedido", "requested_tool": "order_read"})
        assert response.status_code == 200 and response.json()["status"] == "allowed"


class TestGovernanceCLI:
    def run(self, db, *args, user="alice", role="analyst"):
        return main(["governance", "--db", str(db), "--user", user, "--role", role, *args])

    def test_end_to_end(self, tmp_path, capsys):
        db = tmp_path / "g.db"
        model = str(EXAMPLES / "credit-risk-scorer.model.json")
        assessment = str(EXAMPLES / "credit-risk-scorer.assessment.json")
        assert self.run(db, "register", model) == 0
        assert self.run(db, "assess", assessment, "--out", str(tmp_path / "out")) == 0
        assert (tmp_path / "out" / "AI_IMPACT_ASSESSMENT.md").exists()
        assert self.run(db, "submit", "credit-risk-scorer") == 0
        # o mesmo usuário não pode revisar a própria submissão
        assert self.run(db, "review", "credit-risk-scorer", user="alice", role="admin") == 2
        assert self.run(db, "review", "credit-risk-scorer", user="bob", role="admin") == 0
        assert self.run(db, "approve", "credit-risk-scorer", "--reason", "ok", user="bob", role="admin") == 0
        assert self.run(db, "verify", "credit-risk-scorer") == 0
        capsys.readouterr()
        assert self.run(db, "evidence", "credit-risk-scorer") == 0
        assert "EVIDENCE_" in capsys.readouterr().out
        assert self.run(db, "lineage", "credit-risk-scorer", str(EXAMPLES / "credit-risk-scorer.lineage.json")) == 0
        capsys.readouterr()
        assert self.run(db, "lineage", "credit-risk-scorer") == 0
        events = json.loads(capsys.readouterr().out)
        assert events and events[0]["eventType"] == "COMPLETE"
        assert self.run(db, "report") == 0

    def test_errors_return_exit_code_2(self, tmp_path, capsys):
        db = tmp_path / "g.db"
        assert self.run(db, "submit", "inexistente") == 2
        assert "erro:" in capsys.readouterr().err
        assert self.run(db, "register", str(tmp_path / "nao-existe.json")) == 2

    def test_demo_generates_artifacts(self, tmp_path, capsys):
        out = tmp_path / "demo"
        assert main(["governance", "demo", "--dir", str(EXAMPLES), "--out", str(out)]) == 0
        printed = capsys.readouterr().out
        assert "workplace-emotion-monitor" in printed and "bloqueado" in printed
        for name in ("GOVERNANCE_REPORT.md", "DATA_CARD.md"):
            assert (out / name).exists()
        for system in ("support-assistant", "credit-risk-scorer", "workplace-emotion-monitor"):
            for artifact in ("AI_IMPACT_ASSESSMENT.md", "AI_IMPACT_ASSESSMENT.json", "MODEL_CARD.md", "EVIDENCE_MATRIX.md"):
                assert (out / system / artifact).exists()
        assert (out / "credit-risk-scorer" / "openlineage-events.json").exists()
