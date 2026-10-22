"""Trilha de auditoria de governança: append-only, encadeada por hash, protegida por triggers SQLite."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from aegis.audit import evidence_hash

from .common import iso, utc_now

SCHEMA = """
CREATE TABLE IF NOT EXISTS gov_audit (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  model_id TEXT NOT NULL, details_json TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS gov_audit_no_update BEFORE UPDATE ON gov_audit
BEGIN SELECT RAISE(ABORT, 'gov_audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS gov_audit_no_delete BEFORE DELETE ON gov_audit
BEGIN SELECT RAISE(ABORT, 'gov_audit is append-only'); END;
"""
GENESIS = "0" * 64


class AuditTrail:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        self.connection.executescript(SCHEMA)

    def append(self, actor: str, action: str, model_id: str, details: dict[str, Any] | None = None, *, now=None,
               commit: bool = True) -> str:
        previous = self.connection.execute("SELECT hash FROM gov_audit ORDER BY seq DESC LIMIT 1").fetchone()
        prev_hash = previous[0] if previous else GENESIS
        ts = iso(now or utc_now())
        details = details or {}
        digest = evidence_hash({"prev": prev_hash, "ts": ts, "actor": actor, "action": action,
                                "model_id": model_id, "details": details})
        self.connection.execute(
            "INSERT INTO gov_audit (ts, actor, action, model_id, details_json, prev_hash, hash) VALUES (?,?,?,?,?,?,?)",
            (ts, actor, action, model_id, json.dumps(details, sort_keys=True, ensure_ascii=False), prev_hash, digest))
        if commit:
            self.connection.commit()
        return digest

    def events(self, model_id: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT seq, ts, actor, action, model_id, details_json, prev_hash, hash FROM gov_audit"
        params: tuple = ()
        if model_id:
            query += " WHERE model_id = ?"
            params = (model_id,)
        rows = self.connection.execute(query + " ORDER BY seq", params).fetchall()
        keys = ("seq", "ts", "actor", "action", "model_id", "details", "prev_hash", "hash")
        out = []
        for row in rows:
            item = dict(zip(keys, row, strict=True))
            item["details"] = json.loads(item["details"])
            out.append(item)
        return out

    def verify_chain(self) -> bool:
        prev = GENESIS
        for event in self.events():
            expected = evidence_hash({"prev": prev, "ts": event["ts"], "actor": event["actor"],
                                      "action": event["action"], "model_id": event["model_id"],
                                      "details": event["details"]})
            if event["prev_hash"] != prev or event["hash"] != expected:
                return False
            prev = event["hash"]
        return True
