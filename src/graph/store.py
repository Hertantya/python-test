
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Optional

import networkx as nx
from src.graph.schema import GraphNode, GraphEdge


class GraphIntegrityError(Exception):
    """Raised when an operation would violate the integrity of the graph, e.g.
    by adding a node without provenance, or claiming to trace a path that does
    not exist."""


class GraphStore:
    def __init__(self):
        self.g = nx.MultiDiGraph()


    def add_node(self, node: GraphNode) -> None:
        if node.provenance is None:
            raise GraphIntegrityError(
                f"Refusing to add node {node.node_id!r} without provenance."
            )
        self.g.add_node(
            node.node_id,
            node_type=node.node_type,
            attrs=node.attrs,
            provenance=node.provenance.to_dict(),
        )

    def add_edge(self, edge: GraphEdge) -> None:
        if edge.provenance is None:
            raise GraphIntegrityError(
                f"Refusing to add edge {edge.source_id!r}->{edge.target_id!r} "
                f"without provenance."
            )
        if edge.source_id not in self.g or edge.target_id not in self.g:
            raise GraphIntegrityError(
                f"Edge endpoints must exist before linking: "
                f"{edge.source_id} -> {edge.target_id}"
            )
        self.g.add_edge(
            edge.source_id,
            edge.target_id,
            key=edge.edge_type,
            edge_type=edge.edge_type,
            attrs=edge.attrs,
            provenance=edge.provenance.to_dict(),
        )

    def node(self, node_id: str) -> dict[str, Any]:
        if node_id not in self.g:
            raise GraphIntegrityError(f"No such node: {node_id}")
        data = self.g.nodes[node_id]
        if not data.get("provenance"):
            raise GraphIntegrityError(f"Node {node_id} has no provenance; refusing to use it.")
        return data

    def nodes_of_type(self, node_type: str) -> list[str]:
        return [n for n, d in self.g.nodes(data=True) if d.get("node_type") == node_type]

    def edges_from(self, node_id: str, edge_type: Optional[str] = None) -> list[tuple[str, str, dict]]:
        out = []
        for u, v, d in self.g.out_edges(node_id, data=True):
            if edge_type is None or d.get("edge_type") == edge_type:
                out.append((u, v, d))
        return out

    def edges_to(self, node_id: str, edge_type: Optional[str] = None) -> list[tuple[str, str, dict]]:
        out = []
        for u, v, d in self.g.in_edges(node_id, data=True):
            if edge_type is None or d.get("edge_type") == edge_type:
                out.append((u, v, d))
        return out

    def trace_path(self, node_ids: list[str], edge_types: list[str]) -> dict[str, Any]:
        if not node_ids:
            raise GraphIntegrityError("Cannot trace an empty path.")
        if len(edge_types) != len(node_ids) - 1:
            raise GraphIntegrityError(
                f"trace_path expects len(edge_types) == len(node_ids)-1, "
                f"got {len(edge_types)} edge types for {len(node_ids)} nodes."
            )

        parts = []
        for i, nid in enumerate(node_ids):
            data = self.node(nid)  # raises if missing or no provenance
            ntype = data["node_type"]
            parts.append(f"({ntype}:{nid.split(':',1)[-1]})")
            if i < len(edge_types):
                u, v, etype = nid, node_ids[i + 1], edge_types[i]
                if not self.g.has_edge(u, v, key=etype):
                    raise GraphIntegrityError(
                        f"Claimed path edge {u} -[:{etype}]-> {v} does not exist in the "
                        f"graph. Refusing to fabricate a trace."
                    )
                parts.append(f"-[:{etype}]->")
        path_str = "".join(parts)

        terminal = self.node(node_ids[-1])
        prov = terminal["provenance"]
        citation = {
            "source_doc": prov["source_doc"],
            "page": prov["page"],
            "chunk_id": prov["chunk_id"],
            "passage_summary": prov["passage_summary"],
        }
        return {"graph_path": path_str, "citation": citation}


    def breach_action_for_metric(self, metric_node_id: str) -> Optional[dict]:
        """Example of the multi-hop query the brief asks for:
        'what is the breach action if X exceeds its limit, and who is notified?'
        RiskMetric -[:TRIGGERS]-> BreachAction (attrs include 'owner')
        """
        edges = self.edges_from(metric_node_id, edge_type="TRIGGERS")
        if not edges:
            return None
        _, action_id, _ = edges[0]
        action_node = self.node(action_id)
        return {
            "breach_action": action_node["attrs"].get("description"),
            "owner": action_node["attrs"].get("owner"),
            "graph_path": f"(RiskMetric:{metric_node_id.split(':',1)[-1]})-[:TRIGGERS]->"
                          f"(BreachAction:{action_id.split(':',1)[-1]})",
        }

    def to_json(self, path: Path) -> None:
        payload = {
            "nodes": [
                {"id": n, **d} for n, d in self.g.nodes(data=True)
            ],
            "edges": [
                {"source": u, "target": v, **d} for u, v, d in self.g.edges(data=True)
            ],
        }
        path.write_text(json.dumps(payload, indent=2, sort_keys=True))

    @classmethod
    def from_json(cls, path: Path) -> "GraphStore":
        payload = json.loads(path.read_text())
        store = cls()
        for n in payload["nodes"]:
            store.g.add_node(n["id"], node_type=n["node_type"], attrs=n["attrs"], provenance=n["provenance"])
        for e in payload["edges"]:
            store.g.add_edge(
                e["source"], e["target"], key=e["edge_type"],
                edge_type=e["edge_type"], attrs=e["attrs"], provenance=e["provenance"],
            )
        return store
