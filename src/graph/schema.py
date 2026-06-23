from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional, Any


@dataclass(frozen=True)
class Provenance:
    """Attached to every node and every edge. This is what makes a graph
    path traceable back to a source passage (constraint 2)."""

    source_doc: str                 # e.g. "sample_fund_guidelines.pdf"
    page: Optional[int]              # page number in source_doc, None for CSV rows
    chunk_id: str                    # stable id, e.g. "chunk_9c1a" or "csv_row_7"
    passage_summary: str             # short human-readable pointer to the passage
    ingested_at: str                 # ISO8601 timestamp
    extraction_confidence: float     # 0.0-1.0; rule-based parses use 1.0,
                                      # LLM-assisted parses must be < 1.0 until
                                      # a human reviewer raises it (see review gate)
    extraction_method: str           # "rule_based" | "llm_assisted" | "human_entered"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class GraphNode:
    node_id: str
    node_type: str            # "AssetClass" | "RiskMetric" | "Issuer" | ...
    attrs: dict[str, Any] = field(default_factory=dict)
    provenance: Optional[Provenance] = None


@dataclass
class GraphEdge:
    source_id: str
    target_id: str
    edge_type: str            # "HAS_LIMIT" | "TRIGGERS" | ...
    attrs: dict[str, Any] = field(default_factory=dict)
    provenance: Optional[Provenance] = None
