"""Tipos e utilitários compartilhados pelo módulo de governança."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from enum import Enum
from typing import Any

IDENTIFIER = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")

DISCLAIMER = (
    "Este material é evidência de apoio à governança gerada por software. Não constitui "
    "certificação, parecer jurídico nem declaração de conformidade com NIST AI RMF, EU AI Act, "
    "LGPD ou DAMA-DMBOK; a interpretação e a decisão final cabem a pessoas responsáveis."
)


class RiskLevel(str, Enum):
    LOW = "LOW"
    LIMITED = "LIMITED"
    HIGH = "HIGH"
    PROHIBITED = "PROHIBITED"

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK = {RiskLevel.LOW: 0, RiskLevel.LIMITED: 1, RiskLevel.HIGH: 2, RiskLevel.PROHIBITED: 3}


def max_level(*levels: RiskLevel) -> RiskLevel:
    return max(levels, key=lambda level: level.rank)


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def sha256_of(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def require_identifier(name: str, value: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"{name} inválido")
    return value


class GovernanceError(Exception):
    """Violação de regra de governança (transição inválida, aprovação proibida, etc.)."""


class NotFoundError(GovernanceError):
    pass
