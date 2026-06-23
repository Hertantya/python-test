from __future__ import annotations
import csv
from pathlib import Path

import pdfplumber

from src.graph.schema import GraphNode, GraphEdge, Provenance, now_iso
from src.graph.store import GraphStore

GUIDELINES_PDF = "sample_fund_guidelines.pdf"
HOLDINGS_CSV = "sample_holdings.csv"


def _prov(page: int, chunk_id: str, summary: str, confidence: float = 0.95) -> Provenance:
    return Provenance(
        source_doc=GUIDELINES_PDF,
        page=page,
        chunk_id=chunk_id,
        passage_summary=summary,
        ingested_at=now_iso(),
        extraction_confidence=confidence,
        extraction_method="rule_based",
    )


def _csv_prov(row_id: str, summary: str) -> Provenance:
    return Provenance(
        source_doc=HOLDINGS_CSV,
        page=None,
        chunk_id=row_id,
        passage_summary=summary,
        ingested_at=now_iso(),
        extraction_confidence=1.0,
        extraction_method="rule_based",
    )

ASSET_CLASS_LIMITS = [
    ("Singapore Government Securities", 20, 60, 1, "chunk_sec2_sgs"),
    ("MAS Bills", 0, 40, 1, "chunk_sec2_masbills"),
    ("Investment Grade Corporate Bonds", 10, 50, 1, "chunk_sec2_igcorp"),
    ("High Yield Bonds", 0, 15, 1, "chunk_sec2_hy"),
    ("Foreign Currency Bonds (hedged)", 0, 20, 2, "chunk_sec2_fxbonds"),
    ("Structured Credit (ABS/MBS)", 0, 10, 2, "chunk_sec2_structcredit"),
    ("Cash & Cash Equivalents", 5, 25, 2, "chunk_sec2_cash"),
]

NON_IG_CONTRIBUTORS = ["High Yield Bonds", "Structured Credit (ABS/MBS)"]
LIQUID_ASSET_CONTRIBUTORS = ["Singapore Government Securities", "MAS Bills", "Cash & Cash Equivalents"]


def asset_class_id(name: str) -> str:
    return "AssetClass:" + name.lower().replace(" ", "_").replace("&", "and").replace("(", "").replace(")", "").replace("/", "_")


def _base_name(name: str) -> str:
    """Guidelines doc uses e.g. 'Foreign Currency Bonds (hedged)' while the
    holdings CSV uses the shorter 'Foreign Currency Bonds' for the same
    asset class. Normalize both to the part before any parenthetical so
    CSV rows resolve to the correct AssetClass node."""
    return name.split("(")[0].strip().lower()


_BASE_TO_ID = {_base_name(name): asset_class_id(name) for name, *_ in ASSET_CLASS_LIMITS}


def asset_class_id_for_csv_value(csv_asset_class: str) -> str:
    base = _base_name(csv_asset_class)
    if base not in _BASE_TO_ID:
        raise KeyError(f"Holdings CSV asset_class {csv_asset_class!r} does not match any guideline asset class.")
    return _BASE_TO_ID[base]


def build_draft_graph(sample_docs_dir: Path) -> GraphStore:
    store = GraphStore()

    store.add_node(GraphNode(
        node_id="Fund:meridian",
        node_type="Fund",
        attrs={"name": "Meridian Fixed Income Fund", "base_currency": "SGD"},
        provenance=_prov(1, "chunk_sec1_overview", "Section 1 - Fund Overview", confidence=1.0),
    ))

    for name, lo, hi, page, chunk in ASSET_CLASS_LIMITS:
        nid = asset_class_id(name)
        store.add_node(GraphNode(
            node_id=nid,
            node_type="AssetClass",
            attrs={"name": name, "min_pct": lo, "max_pct": hi},
            provenance=_prov(page, chunk, f"Section 2 allocation table - {name} ({lo}-{hi}% of NAV)"),
        ))

    store.add_node(GraphNode(
        node_id="Aggregate:non_ig",
        node_type="Aggregate",
        attrs={"name": "Aggregate non-investment-grade exposure", "max_pct": 20},
        provenance=_prov(2, "chunk_sec2_nonig_note",
                          "Section 2 note - aggregate HY + structured credit exposure cap 20% of NAV"),
    ))
    for name in NON_IG_CONTRIBUTORS:
        store.add_edge(GraphEdge(
            source_id=asset_class_id(name), target_id="Aggregate:non_ig", edge_type="CONTRIBUTES_TO",
            attrs={}, provenance=_prov(2, "chunk_sec2_nonig_note", "Same note defines HY + StructCredit as contributors"),
        ))

    store.add_node(GraphNode(
        node_id="Aggregate:liquid_assets",
        node_type="Aggregate",
        attrs={"name": "Liquid assets ratio", "min_pct": 25, "min_pct_stress": 35},
        provenance=_prov(2, "chunk_sec3_3_liquidity",
                          "Section 3.3 - SGS + MAS Bills + Cash must be >= 25% NAV (normal), 35% (stress)"),
    ))
    for name in LIQUID_ASSET_CONTRIBUTORS:
        store.add_edge(GraphEdge(
            source_id=asset_class_id(name), target_id="Aggregate:liquid_assets", edge_type="CONTRIBUTES_TO",
            attrs={}, provenance=_prov(2, "chunk_sec3_3_liquidity", "Section 3.3 defines the liquid-asset basket"),
        ))

    store.add_node(GraphNode(
        node_id="RiskMetric:modified_duration",
        node_type="RiskMetric",
        attrs={"name": "Modified Duration", "min": 2.0, "max": 6.5, "unit": "years"},
        provenance=_prov(2, "chunk_sec3_1_duration", "Section 3.1 - Modified Duration limit 2.0-6.5 years"),
    ))
    store.add_node(GraphNode(
        node_id="BreachAction:duration_breach",
        node_type="BreachAction",
        attrs={"description": "PM notification within 1 hour", "owner": "Portfolio Manager"},
        provenance=_prov(2, "chunk_sec3_1_duration", "Section 3.1 - Breach Action column for Modified Duration"),
    ))
    store.add_edge(GraphEdge(
        source_id="RiskMetric:modified_duration", target_id="BreachAction:duration_breach",
        edge_type="TRIGGERS", attrs={},
        provenance=_prov(2, "chunk_sec3_1_duration", "Section 3.1 risk table row"),
    ))

    store.add_node(GraphNode(
        node_id="RiskMetric:dv01",
        node_type="RiskMetric",
        attrs={"name": "Portfolio DV01", "max": 85000, "unit": "SGD per bp"},
        provenance=_prov(2, "chunk_sec3_1_dv01", "Section 3.1 - Portfolio DV01 limit SGD 85,000 per bp"),
    ))
    store.add_node(GraphNode(
        node_id="BreachAction:dv01_breach",
        node_type="BreachAction",
        attrs={"description": "Risk Committee alert", "owner": "Risk Committee"},
        provenance=_prov(2, "chunk_sec3_1_dv01", "Section 3.1 - Breach Action column for DV01"),
    ))
    store.add_edge(GraphEdge(
        source_id="RiskMetric:dv01", target_id="BreachAction:dv01_breach",
        edge_type="TRIGGERS", attrs={},
        provenance=_prov(2, "chunk_sec3_1_dv01", "Section 3.1 risk table row"),
    ))


    store.add_node(GraphNode(
        node_id="Concentration:single_issuer",
        node_type="Aggregate",
        attrs={"name": "Single issuer concentration (ex-SG govt)", "max_pct": 8},
        provenance=_prov(2, "chunk_sec3_2_single_issuer",
                          "Section 3.2 - no single issuer (excl. Singapore Govt) > 8% of NAV"),
    ))
    store.add_node(GraphNode(
        node_id="Concentration:gre",
        node_type="Aggregate",
        attrs={"name": "GRE concentration", "max_pct": 12},
        provenance=_prov(2, "chunk_sec3_2_gre",
                          "Section 3.2 - government-related entities capped at 12% per issuer"),
    ))


    issuers_seen: dict[str, str] = {}
    with open(sample_docs_dir / HOLDINGS_CSV, newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=2):  # row 1 is header
            row_id = f"csv_row_{i}"
            issuer_name = row["issuer_name"]
            issuer_id = "Issuer:" + issuer_name.lower().replace(" ", "_").replace(".", "")
            if issuer_id not in issuers_seen:
                store.add_node(GraphNode(
                    node_id=issuer_id,
                    node_type="Issuer",
                    attrs={
                        "name": issuer_name,
                        "issuer_type": row["issuer_type"],
                        "credit_rating": row["credit_rating"] or None,
                        "downgraded_from": row["downgraded_from"] or None,
                        "parent_issuer": row["parent_issuer"] or None,
                    },
                    provenance=_csv_prov(row_id, f"holdings row for issuer {issuer_name}"),
                ))
                issuers_seen[issuer_id] = issuer_name

                parent = row["parent_issuer"]
                if parent:
                    parent_id = "Issuer:" + parent.lower().replace(" ", "_")
                    if parent_id not in issuers_seen:
                        store.add_node(GraphNode(
                            node_id=parent_id,
                            node_type="Issuer",
                            attrs={"name": parent, "issuer_type": "parent_group"},
                            provenance=_csv_prov(row_id, f"parent_issuer column points to {parent}"),
                        ))
                        issuers_seen[parent_id] = parent
                        store.add_edge(GraphEdge(
                            source_id=parent_id, target_id="Concentration:gre", edge_type="SUBJECT_TO_CAP",
                            attrs={}, provenance=_prov(2, "chunk_sec3_2_gre",
                                                        "Section 3.2 - GRE cap applies at parent-issuer level (Firm B grouping)"),
                        ))
                    store.add_edge(GraphEdge(
                        source_id=issuer_id, target_id=parent_id, edge_type="ROLLS_UP_TO",
                        attrs={}, provenance=_csv_prov(row_id, f"{issuer_name} rolls up to {parent}"),
                    ))

                # Link issuer to the concentration cap it is subject to, per Section 3.2.
                issuer_type = row["issuer_type"]
                if issuer_type == "corporate":
                    store.add_edge(GraphEdge(
                        source_id=issuer_id, target_id="Concentration:single_issuer", edge_type="SUBJECT_TO_CAP",
                        attrs={}, provenance=_prov(2, "chunk_sec3_2_single_issuer",
                                                    "Section 3.2 - single issuer cap excludes SG govt, applies to corporates"),
                    ))
                elif issuer_type == "GRE":
                    store.add_edge(GraphEdge(
                        source_id=issuer_id, target_id="Concentration:gre", edge_type="SUBJECT_TO_CAP",
                        attrs={}, provenance=_prov(2, "chunk_sec3_2_gre",
                                                    "Section 3.2 - GRE issuers capped at 12% per issuer (Firm A grouping)"),
                    ))

            ac_id = asset_class_id_for_csv_value(row["asset_class"])
            pos_id = f"Position:{row['instrument_id']}"
            store.add_node(GraphNode(
                node_id=pos_id,
                node_type="Position",
                attrs={
                    "instrument_id": row["instrument_id"],
                    "instrument_name": row["instrument_name"],
                    "market_value_sgd": float(row["market_value_sgd"]),
                    "modified_duration": float(row["modified_duration"]),
                },
                provenance=_csv_prov(row_id, f"holdings row {row['instrument_id']}"),
            ))
            store.add_edge(GraphEdge(
                source_id=pos_id, target_id=ac_id, edge_type="BELONGS_TO", attrs={},
                provenance=_csv_prov(row_id, f"{row['instrument_id']} asset_class column"),
            ))
            store.add_edge(GraphEdge(
                source_id=pos_id, target_id=issuer_id, edge_type="ISSUED_BY", attrs={},
                provenance=_csv_prov(row_id, f"{row['instrument_id']} issuer_name column"),
            ))

    return store


def main():
    repo_root = Path(__file__).resolve().parents[2]
    sample_docs_dir = repo_root / "sample_docs"
    out_path = repo_root / "data" / "graph" / "draft_graph.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    store = build_draft_graph(sample_docs_dir)
    store.to_json(out_path)
    print(f"Draft graph written to {out_path}")
    print(f"  nodes: {store.g.number_of_nodes()}  edges: {store.g.number_of_edges()}")
    print("This is a DRAFT. Run `python run.py review` before the engine can use it.")


if __name__ == "__main__":
    main()
