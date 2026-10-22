"""Linhagem de dados e modelo: dataset -> features -> treino -> modelo -> endpoint.

Grafo mínimo e verificável (sem ciclos). A exportação segue a *estrutura* de um `RunEvent` do
OpenLineage (eventType, eventTime, run.runId, job, inputs, outputs, producer, schemaURL); ela não foi
validada contra um backend (Marquez/DataHub) neste repositório.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from .common import GovernanceError, iso, require_identifier, sha256_of, utc_now

NODE_KINDS = ("dataset", "feature_set", "training_dataset", "model", "endpoint")
PRODUCER = "https://github.com/Yuri-Fernando/AegisLLM/tree/main/aegis/governance"
SCHEMA_URL = "https://openlineage.io/spec/1-0-5/OpenLineage.json#/$defs/RunEvent"


@dataclass(frozen=True)
class LineageNode:
    node_id: str
    kind: str
    version: str = "1"
    attributes: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        require_identifier("node_id", self.node_id)
        if self.kind not in NODE_KINDS:
            raise ValueError(f"kind inválido: {self.kind}")


@dataclass(frozen=True)
class LineageEdge:
    source: str
    target: str
    job: str  # transformação que produz `target` a partir de `source`


class LineageGraph:
    def __init__(self, namespace: str = "aegis"):
        self.namespace = require_identifier("namespace", namespace)
        self.nodes: dict[str, LineageNode] = {}
        self.edges: list[LineageEdge] = []

    def add_node(self, node: LineageNode) -> None:
        if node.node_id in self.nodes:
            raise ValueError(f"nó duplicado: {node.node_id}")
        self.nodes[node.node_id] = node

    def add_edge(self, source: str, target: str, job: str) -> None:
        require_identifier("job", job)
        for node_id in (source, target):
            if node_id not in self.nodes:
                raise ValueError(f"nó inexistente: {node_id}")
        if source == target or source in self.downstream(target):
            raise GovernanceError("a aresta criaria um ciclo na linhagem")
        edge = LineageEdge(source, target, job)
        if edge not in self.edges:
            self.edges.append(edge)

    def upstream(self, node_id: str) -> set[str]:
        return self._walk(node_id, forward=False)

    def downstream(self, node_id: str) -> set[str]:
        return self._walk(node_id, forward=True)

    def _walk(self, node_id: str, *, forward: bool) -> set[str]:
        if node_id not in self.nodes:
            raise ValueError(f"nó inexistente: {node_id}")
        seen: set[str] = set()
        frontier = [node_id]
        while frontier:
            current = frontier.pop()
            for edge in self.edges:
                start, end = (edge.source, edge.target) if forward else (edge.target, edge.source)
                if start == current and end not in seen:
                    seen.add(end)
                    frontier.append(end)
        return seen

    def root_datasets(self, node_id: str) -> list[str]:
        """Datasets de origem (sem predecessores) que alimentam `node_id`."""
        origins = self.upstream(node_id) | {node_id}
        has_parent = {edge.target for edge in self.edges}
        return sorted(n for n in origins if n not in has_parent and self.nodes[n].kind == "dataset")

    def to_dict(self) -> dict[str, Any]:
        return {
            "namespace": self.namespace,
            "nodes": [{"node_id": n.node_id, "kind": n.kind, "version": n.version, "attributes": n.attributes}
                      for n in self.nodes.values()],
            "edges": [{"source": e.source, "target": e.target, "job": e.job} for e in self.edges],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LineageGraph:
        graph = cls(data.get("namespace", "aegis"))
        for node in data.get("nodes", []):
            graph.add_node(LineageNode(**node))
        for edge in data.get("edges", []):
            graph.add_edge(edge["source"], edge["target"], edge["job"])
        return graph

    def to_openlineage_events(self, *, event_time: str | None = None) -> list[dict[str, Any]]:
        """Um evento COMPLETE por (job, saída), com todas as entradas daquela transformação."""
        when = event_time or iso(utc_now())
        grouped: dict[tuple[str, str], list[str]] = {}
        for edge in self.edges:
            grouped.setdefault((edge.job, edge.target), []).append(edge.source)
        events = []
        for (job, target), sources in sorted(grouped.items()):
            run_id = str(uuid.UUID(sha256_of([self.namespace, job, target, sorted(sources)])[:32]))
            events.append({
                "eventType": "COMPLETE",
                "eventTime": when,
                "producer": PRODUCER,
                "schemaURL": SCHEMA_URL,
                "run": {"runId": run_id},
                "job": {"namespace": self.namespace, "name": job},
                "inputs": [self._dataset(s) for s in sorted(sources)],
                "outputs": [self._dataset(target)],
            })
        return events

    def _dataset(self, node_id: str) -> dict[str, Any]:
        node = self.nodes[node_id]
        return {"namespace": self.namespace, "name": node.node_id,
                "facets": {"aegisNode": {"_producer": PRODUCER, "_schemaURL": SCHEMA_URL,
                                         "kind": node.kind, "version": node.version}}}
