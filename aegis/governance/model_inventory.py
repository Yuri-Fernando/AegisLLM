"""Inventário de modelos/sistemas de IA: quem é dono, para quê, com quais dados e qual o risco."""
from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass, replace
from datetime import timedelta
from typing import Any

from .common import (
    NotFoundError,
    RiskLevel,
    iso,
    parse_iso,
    require_identifier,
    utc_now,
)

DEPLOYMENT_STATUSES = ("planned", "development", "staging", "production", "retired")
APPROVAL_STATUSES = ("NOT_SUBMITTED", "SUBMITTED", "IN_REVIEW", "APPROVED", "RESTRICTED_APPROVED",
                     "REJECTED", "REVOKED", "EXPIRED")
RISK_VALUES = tuple(level.value for level in RiskLevel) + ("UNASSESSED",)
DEFAULT_REVIEW_DAYS = {"LOW": 365, "LIMITED": 180, "HIGH": 90, "PROHIBITED": 30, "UNASSESSED": 30}

FIELDS = ("model_id", "owner", "business_owner", "technical_owner", "purpose", "model_type", "provider",
          "version", "dataset", "personal_data", "risk_level", "deployment_status", "approval_status",
          "last_review", "next_review")

# Colunas vêm da constante FIELDS (nunca de entrada externa); valores sempre via parâmetros `?`.
_COLUMNS = ", ".join(FIELDS)
_SELECT = f"SELECT {_COLUMNS} FROM gov_models"  # noqa: S608  # nosec B608
_INSERT = f"INSERT INTO gov_models ({_COLUMNS}) VALUES ({', '.join('?' * len(FIELDS))})"  # noqa: S608  # nosec B608
_UPDATE = f"UPDATE gov_models SET {', '.join(f'{f} = ?' for f in FIELDS[1:])} WHERE model_id = ?"  # noqa: S608  # nosec B608

SCHEMA = """
CREATE TABLE IF NOT EXISTS gov_models (
  model_id TEXT PRIMARY KEY, owner TEXT NOT NULL, business_owner TEXT NOT NULL,
  technical_owner TEXT NOT NULL, purpose TEXT NOT NULL, model_type TEXT NOT NULL,
  provider TEXT NOT NULL, version TEXT NOT NULL, dataset TEXT NOT NULL,
  personal_data INTEGER NOT NULL, risk_level TEXT NOT NULL, deployment_status TEXT NOT NULL,
  approval_status TEXT NOT NULL, last_review TEXT, next_review TEXT
);
"""


@dataclass(frozen=True)
class ModelRecord:
    model_id: str
    owner: str
    business_owner: str
    technical_owner: str
    purpose: str
    model_type: str
    provider: str
    version: str
    dataset: str
    personal_data: bool
    risk_level: str = "UNASSESSED"
    deployment_status: str = "planned"
    approval_status: str = "NOT_SUBMITTED"
    last_review: str | None = None
    next_review: str | None = None

    def __post_init__(self) -> None:
        require_identifier("model_id", self.model_id)
        for name in ("owner", "business_owner", "technical_owner", "purpose", "model_type", "provider",
                     "version", "dataset"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"{name} é obrigatório")
        if self.risk_level not in RISK_VALUES:
            raise ValueError("risk_level inválido")
        if self.deployment_status not in DEPLOYMENT_STATUSES:
            raise ValueError("deployment_status inválido")
        if self.approval_status not in APPROVAL_STATUSES:
            raise ValueError("approval_status inválido")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ModelRecord:
        unknown = set(data) - set(FIELDS)
        if unknown:
            raise ValueError(f"campos desconhecidos: {sorted(unknown)}")
        return cls(**data)


class ModelInventory:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        self.connection.executescript(SCHEMA)

    def register(self, record: ModelRecord) -> ModelRecord:
        if self.exists(record.model_id):
            raise ValueError(f"model_id já registrado: {record.model_id}")
        self._write(record, insert=True)
        return record

    def exists(self, model_id: str) -> bool:
        row = self.connection.execute("SELECT 1 FROM gov_models WHERE model_id = ?", (model_id,)).fetchone()
        return row is not None

    def get(self, model_id: str) -> ModelRecord:
        row = self.connection.execute(f"{_SELECT} WHERE model_id = ?", (model_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"modelo não encontrado: {model_id}")
        return self._from_row(row)

    def list_models(self, *, risk_level: str | None = None, approval_status: str | None = None) -> list[ModelRecord]:
        rows = self.connection.execute(f"{_SELECT} ORDER BY model_id").fetchall()
        records = [self._from_row(row) for row in rows]
        if risk_level:
            records = [r for r in records if r.risk_level == risk_level]
        if approval_status:
            records = [r for r in records if r.approval_status == approval_status]
        return records

    def update(self, model_id: str, /, **changes: Any) -> ModelRecord:
        if "model_id" in changes:
            raise ValueError("model_id é imutável")
        current = self.get(model_id)
        updated = replace(current, **changes)  # revalida via __post_init__
        self._write(updated, insert=False)
        return updated

    def remove(self, model_id: str) -> None:
        self.get(model_id)
        self.connection.execute("DELETE FROM gov_models WHERE model_id = ?", (model_id,))
        self.connection.commit()

    def mark_reviewed(self, model_id: str, *, now=None) -> ModelRecord:
        record = self.get(model_id)
        moment = now or utc_now()
        days = DEFAULT_REVIEW_DAYS[record.risk_level]
        return self.update(model_id, last_review=iso(moment), next_review=iso(moment + timedelta(days=days)))

    def overdue_reviews(self, *, now=None) -> list[ModelRecord]:
        moment = now or utc_now()
        return [r for r in self.list_models()
                if r.deployment_status != "retired" and (r.next_review is None or parse_iso(r.next_review) < moment)]

    def _write(self, record: ModelRecord, *, insert: bool) -> None:
        values = [int(v) if isinstance(v, bool) else v for v in (getattr(record, f) for f in FIELDS)]
        if insert:
            self.connection.execute(_INSERT, values)
        else:
            self.connection.execute(_UPDATE, values[1:] + [values[0]])
        self.connection.commit()

    @staticmethod
    def _from_row(row: tuple) -> ModelRecord:
        data = dict(zip(FIELDS, row, strict=True))
        data["personal_data"] = bool(data["personal_data"])
        return ModelRecord(**data)
