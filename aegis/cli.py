"""CLI local: `python -m aegis governance ...` (ou `aegis governance ...` após instalar o pacote).

Identidade (`--tenant/--user/--role`) é autodeclarada: a CLI é uma ferramenta de laboratório local,
sem autenticação. Quem precisa de autenticação real usa a API (`/v1/governance`).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aegis.auth import Principal
from aegis.governance import (
    AssessmentInput,
    DataCard,
    GovernanceError,
    GovernanceService,
    LineageGraph,
    ModelRecord,
)
from aegis.governance.compliance_mapping import render_markdown as render_matrix
from aegis.governance.impact_assessment import write_artifacts


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _principal(args: argparse.Namespace) -> Principal:
    return Principal(args.tenant, args.user, args.role)


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True, default=str))


def _demo(args: argparse.Namespace, service: GovernanceService) -> int:
    source, out = Path(args.dir), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    analyst = Principal("demo", "alice", "analyst")
    admin = Principal("demo", "bob", "admin")
    for model_file in sorted(source.glob("*.model.json")):
        model_id = model_file.name.removesuffix(".model.json")
        service.register_model(analyst, ModelRecord.from_dict(_load(str(model_file))))
        result = service.assess(analyst, AssessmentInput.from_dict(_load(str(source / f"{model_id}.assessment.json"))))
        folder = out / model_id
        write_artifacts(result, folder)
        lineage_file = source / f"{model_id}.lineage.json"
        if lineage_file.exists():
            graph = LineageGraph.from_dict(_load(str(lineage_file)))
            service.set_lineage(analyst, model_id, graph)
            (folder / "openlineage-events.json").write_text(
                json.dumps(graph.to_openlineage_events(), ensure_ascii=False, indent=2), encoding="utf-8")
        status = f"{model_id}: score={result.score} classe={result.level.value} decisão={result.decision}"
        try:
            service.submit(analyst, model_id)
            service.start_review(admin, model_id)
            service.approve(admin, model_id, "aprovação de demonstração")
            status += " -> " + service.workflow.get(model_id)["status"]
        except GovernanceError as exc:
            status += f" -> bloqueado ({exc})"
        print(status)
        (folder / "MODEL_CARD.md").write_text(service.model_card(model_id).render_markdown(), encoding="utf-8")
        record = service.inventory.get(model_id)
        (folder / "EVIDENCE_MATRIX.md").write_text(
            render_matrix(model_id, service.evidence_matrix(model_id), record.risk_level), encoding="utf-8")
    card_file = source / "customer-data.datacard.json"
    if card_file.exists():
        card = DataCard.from_dict(_load(str(card_file)))
        (out / "DATA_CARD.md").write_text(card.render_markdown(), encoding="utf-8")
    (out / "GOVERNANCE_REPORT.md").write_text(service.report(), encoding="utf-8")
    print(f"artefatos gravados em {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="aegis")
    sub = root.add_subparsers(dest="area", required=True)
    gov = sub.add_parser("governance", help="governança de IA")
    gov.add_argument("--db", default="governance.db", help="arquivo SQLite (padrão: governance.db)")
    gov.add_argument("--tenant", default="local")
    gov.add_argument("--user", default="cli-user")
    gov.add_argument("--role", default="analyst")
    cmd = gov.add_subparsers(dest="command", required=True)
    cmd.add_parser("list")
    cmd.add_parser("report")
    for name in ("register", "assess"):
        p = cmd.add_parser(name)
        p.add_argument("file")
        if name == "assess":
            p.add_argument("--out", default=None, help="diretório para AI_IMPACT_ASSESSMENT.md/.json")
    for name in ("submit", "review", "verify", "gate", "evidence", "card"):
        cmd.add_parser(name).add_argument("model_id")
    for name in ("approve", "reject", "revoke"):
        p = cmd.add_parser(name)
        p.add_argument("model_id")
        p.add_argument("--reason", required=True)
    p = cmd.add_parser("lineage")
    p.add_argument("model_id")
    p.add_argument("file", nargs="?", help="JSON do grafo; sem ele, exporta eventos OpenLineage")
    p = cmd.add_parser("attest")
    p.add_argument("model_id")
    p.add_argument("control_id")
    p = cmd.add_parser("demo")
    p.add_argument("--dir", default="examples/governance")
    p.add_argument("--out", default="output/governance-demo")
    return root


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # consoles Windows cp1252 quebram acentos
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")
    # a demo usa banco em memória para não deixar estado entre execuções
    service = GovernanceService(":memory:" if args.command == "demo" else args.db)
    who = _principal(args)
    try:
        if args.command == "demo":
            return _demo(args, service)
        if args.command == "list":
            _print([r.to_dict() for r in service.inventory.list_models()])
        elif args.command == "report":
            print(service.report())
        elif args.command == "register":
            _print(service.register_model(who, ModelRecord.from_dict(_load(args.file))).to_dict())
        elif args.command == "assess":
            result = service.assess(who, AssessmentInput.from_dict(_load(args.file)))
            if args.out:
                write_artifacts(result, args.out)
            _print(result.to_dict())
        elif args.command == "submit":
            _print(service.submit(who, args.model_id))
        elif args.command == "review":
            _print(service.start_review(who, args.model_id))
        elif args.command == "approve":
            _print(service.approve(who, args.model_id, args.reason))
        elif args.command == "reject":
            _print(service.reject(who, args.model_id, args.reason))
        elif args.command == "revoke":
            _print(service.revoke(who, args.model_id, args.reason))
        elif args.command == "verify":
            v = service.verify_approval(args.model_id)
            _print(v.__dict__)
            return 0 if v.valid else 1
        elif args.command == "gate":
            gate = service.policy_gate(args.model_id)
            _print({"passed": gate["passed"], "blockers": [c.__dict__ for c in gate["blockers"]],
                    "warnings": [c.__dict__ for c in gate["warnings"]]})
            return 0 if gate["passed"] else 1
        elif args.command == "evidence":
            record = service.inventory.get(args.model_id)
            print(render_matrix(args.model_id, service.evidence_matrix(args.model_id), record.risk_level))
        elif args.command == "card":
            print(service.model_card(args.model_id).render_markdown())
        elif args.command == "lineage":
            if args.file:
                service.set_lineage(who, args.model_id, LineageGraph.from_dict(_load(args.file)))
                print("linhagem registrada")
            else:
                graph = service.lineage(args.model_id)
                if graph is None:
                    print("sem linhagem registrada", file=sys.stderr)
                    return 1
                _print(graph.to_openlineage_events())
        elif args.command == "attest":
            service.attest(who, args.model_id, args.control_id)
            print("atestação registrada")
    except (GovernanceError, ValueError, OSError, KeyError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
