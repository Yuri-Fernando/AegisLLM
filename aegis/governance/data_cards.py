"""Data card (documentação de dataset). Campos ausentes são exibidos como "Não informado"."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .common import DISCLAIMER, require_identifier

NOT_PROVIDED = "Não informado"


@dataclass(frozen=True)
class DataCard:
    dataset_id: str
    description: str
    owner: str
    source: str | None = None
    collection_method: str | None = None
    contains_personal_data: bool = False
    contains_sensitive_data: bool = False
    legal_basis: str | None = None  # LGPD Art. 7/11 — informado por quem responde pelo dado
    retention: str | None = None
    known_biases: tuple[str, ...] = ()
    quality_checks: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_identifier("dataset_id", self.dataset_id)
        if self.contains_sensitive_data and not self.contains_personal_data:
            raise ValueError("dado sensível implica dado pessoal")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DataCard:
        data = dict(data)
        for key in ("known_biases", "quality_checks"):
            data[key] = tuple(data.get(key, ()))
        return cls(**data)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["known_biases"] = list(self.known_biases)
        data["quality_checks"] = list(self.quality_checks)
        return data

    def gaps(self) -> list[str]:
        """Lacunas objetivas de documentação (não é parecer jurídico)."""
        found = []
        if self.contains_personal_data and not self.legal_basis:
            found.append("dados pessoais sem base legal informada")
        if not self.source:
            found.append("origem não informada")
        if not self.retention:
            found.append("retenção não informada")
        if not self.quality_checks:
            found.append("nenhuma verificação de qualidade informada")
        return found

    def render_markdown(self) -> str:
        lines = [
            f"# Data Card — `{self.dataset_id}`", "", self.description, "",
            f"- Responsável: {self.owner}",
            f"- Origem: {self.source or NOT_PROVIDED}",
            f"- Coleta: {self.collection_method or NOT_PROVIDED}",
            f"- Dados pessoais: {'sim' if self.contains_personal_data else 'não'} · "
            f"sensíveis: {'sim' if self.contains_sensitive_data else 'não'}",
            f"- Base legal: {self.legal_basis or NOT_PROVIDED}",
            f"- Retenção: {self.retention or NOT_PROVIDED}", "",
            "## Vieses conhecidos", "",
        ]
        lines += [f"- {b}" for b in self.known_biases] or [NOT_PROVIDED]
        lines += ["", "## Verificações de qualidade", ""]
        lines += [f"- {q}" for q in self.quality_checks] or [NOT_PROVIDED]
        gaps = self.gaps()
        lines += ["", "## Lacunas de documentação", ""]
        lines += [f"- {g}" for g in gaps] or ["- nenhuma lacuna objetiva detectada"]
        lines += ["", "## Aviso", "", DISCLAIMER, ""]
        return "\n".join(lines)
