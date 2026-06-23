from __future__ import annotations
from decimal import Decimal
from typing import Any

from src.graph.store import GraphStore, GraphIntegrityError
from src.computation.figures import (
    Figure, dec, format_percent, format_utilization, format_money, round_pct,
)

NON_IG_ASSET_CLASSES = ["AssetClass:high_yield_bonds", "AssetClass:structured_credit_abs_mbs"]

# Standard rating scale, best to worst. BB+ and below = sub-investment-grade.
RATING_ORDER = [
    "AAA", "AA+", "AA", "AA-", "A+", "A", "A-",
    "BBB+", "BBB", "BBB-",
    "BB+", "BB", "BB-", "B+", "B", "B-", "CCC+", "CCC", "CCC-", "CC", "C", "D",
]
IG_CUTOFF_INDEX = RATING_ORDER.index("BBB-")  # ratings at or before this index are IG


def is_sub_ig_rating(rating: str | None) -> bool:
    if not rating or rating not in RATING_ORDER:
        return False
    return RATING_ORDER.index(rating) > IG_CUTOFF_INDEX


class ComputationEngine:
    def __init__(self, store: GraphStore, config: dict[str, Any]):
        self.store = store
        self.config = config
        self.util_fmt = config["output"]["utilization_format"]
        self.places = config["output"]["value_decimal_places"]
        self._nav: Decimal | None = None

    # ---------- shared lookups ----------

    def positions_of_asset_class(self, ac_node_id: str) -> list[dict]:
        out = []
        for pos_id, _, _ in self.store.edges_to(ac_node_id, edge_type="BELONGS_TO"):
            out.append({"id": pos_id, **self.store.node(pos_id)["attrs"]})
        return out

    def all_positions(self) -> list[dict]:
        out = []
        for nid in self.store.nodes_of_type("Position"):
            out.append({"id": nid, **self.store.node(nid)["attrs"]})
        return out

    def issuer_of_position(self, pos_id: str) -> dict | None:
        edges = self.store.edges_from(pos_id, edge_type="ISSUED_BY")
        if not edges:
            return None
        _, issuer_id, _ = edges[0]
        return {"id": issuer_id, **self.store.node(issuer_id)["attrs"]}

    def nav(self) -> Decimal:
        if self._nav is None:
            total = Decimal(0)
            for p in self.all_positions():
                total += dec(p["market_value_sgd"])
            self._nav = total
        return self._nav

    def pct_of_nav(self, amount: Decimal) -> Decimal:
        return (amount / self.nav()) * Decimal(100)

    # ---------- Phase 3: allocation figures ----------

    def allocation_figures(self) -> list[Figure]:
        order = [
            ("Singapore Government Securities", "AssetClass:singapore_government_securities"),
            ("MAS Bills", "AssetClass:mas_bills"),
            ("Investment Grade Corporate Bonds", "AssetClass:investment_grade_corporate_bonds"),
            ("High Yield Bonds", "AssetClass:high_yield_bonds"),
            ("Foreign Currency Bonds (hedged)", "AssetClass:foreign_currency_bonds_hedged"),
            ("Structured Credit (ABS/MBS)", "AssetClass:structured_credit_abs_mbs"),
            ("Cash & Cash Equivalents", "AssetClass:cash_and_cash_equivalents"),
        ]
        figures = []
        for label, ac_id in order:
            node = self.store.node(ac_id)
            min_pct, max_pct = node["attrs"]["min_pct"], node["attrs"]["max_pct"]
            positions = self.positions_of_asset_class(ac_id)
            amount = sum((dec(p["market_value_sgd"]) for p in positions), Decimal(0))
            value_pct = self.pct_of_nav(amount)

            if value_pct < min_pct:
                status, util = "BREACH", None
            elif value_pct > max_pct:
                status, util = "BREACH", value_pct / Decimal(max_pct) * 100
            else:
                status, util = "OK", value_pct / Decimal(max_pct) * 100

            trace = self.store.trace_path([ac_id], [])
            figures.append(Figure(
                figure=f"allocation_{ac_id.split(':',1)[1]}",
                label=label,
                section="Allocation",
                value=format_percent(value_pct, self.places),
                raw_value=float(value_pct),
                limit=f"{min_pct}\u2013{max_pct}%",
                utilization=format_utilization(util, self.util_fmt, self.places) if util is not None else "n/a",
                status=status,
                graph_path=trace["graph_path"],
                citation=trace["citation"],
            ))
        return figures

    # ---------- Aggregate non-IG exposure (constraint 5 lever #1) ----------

    def non_ig_figure(self) -> Figure:
        hy_id = "AssetClass:high_yield_bonds"
        sc_id = "AssetClass:structured_credit_abs_mbs"
        hy_positions = self.positions_of_asset_class(hy_id)
        sc_positions = self.positions_of_asset_class(sc_id)
        base_amount = sum((dec(p["market_value_sgd"]) for p in hy_positions + sc_positions), Decimal(0))

        extra_amount = Decimal(0)
        if self.config["non_ig"]["include_fallen_angels_by_rating"]:
            base_ids = {p["id"] for p in hy_positions + sc_positions}
            for p in self.all_positions():
                if p["id"] in base_ids:
                    continue
                issuer = self.issuer_of_position(p["id"])
                rating = issuer["credit_rating"] if issuer else None
                if is_sub_ig_rating(rating):
                    extra_amount += dec(p["market_value_sgd"])

        total = base_amount + extra_amount
        value_pct = self.pct_of_nav(total)
        node = self.store.node("Aggregate:non_ig")
        max_pct = node["attrs"]["max_pct"]
        status = "BREACH" if value_pct > max_pct else ("AT LIMIT" if value_pct == max_pct else "OK")
        util = value_pct / Decimal(max_pct) * 100

        for src in (hy_id, sc_id):
            if not self.store.g.has_edge(src, "Aggregate:non_ig", key="CONTRIBUTES_TO"):
                raise GraphIntegrityError(f"Missing CONTRIBUTES_TO edge {src} -> Aggregate:non_ig")
        graph_path = (
            "(AssetClass:high_yield)-[:CONTRIBUTES_TO]->(Aggregate:non_ig)"
            "<-[:CONTRIBUTES_TO]-(AssetClass:structured_credit)"
        )
        if self.config["non_ig"]["include_fallen_angels_by_rating"] and extra_amount > 0:
            graph_path += "  +  fallen-angel positions joined via ISSUED_BY -> Issuer.credit_rating"
        citation = node["provenance"]

        return Figure(
            figure="aggregate_non_ig_exposure",
            label="Aggregate non-IG exposure",
            section="Aggregate",
            value=format_percent(value_pct, self.places),
            raw_value=float(value_pct),
            limit=f"max {max_pct}%",
            utilization=format_utilization(util, self.util_fmt, self.places),
            status=status,
            graph_path=graph_path,
            citation={
                "source_doc": citation["source_doc"], "page": citation["page"],
                "chunk_id": citation["chunk_id"], "passage_summary": citation["passage_summary"],
            },
        )

    # ---------- Concentration: largest single corporate issuer ----------

    def single_issuer_figure(self) -> Figure:
        totals: dict[str, Decimal] = {}
        for p in self.all_positions():
            issuer = self.issuer_of_position(p["id"])
            if not issuer or issuer["issuer_type"] != "corporate":
                continue
            totals[issuer["id"]] = totals.get(issuer["id"], Decimal(0)) + dec(p["market_value_sgd"])

        largest_id, largest_amount = max(totals.items(), key=lambda kv: kv[1])
        value_pct = self.pct_of_nav(largest_amount)

        node = self.store.node("Concentration:single_issuer")
        max_pct = node["attrs"]["max_pct"]
        status = "BREACH" if value_pct > max_pct else ("AT LIMIT" if value_pct == max_pct else "OK")
        util = value_pct / Decimal(max_pct) * 100

        trace = self.store.trace_path([largest_id, "Concentration:single_issuer"], ["SUBJECT_TO_CAP"])
        return Figure(
            figure="largest_single_corporate_issuer",
            label="Largest single corporate issuer",
            section="Concentration",
            value=format_percent(value_pct, self.places),
            raw_value=float(value_pct),
            limit=f"max {max_pct}%",
            utilization=format_utilization(util, self.util_fmt, self.places),
            status=status,
            graph_path=trace["graph_path"],
            citation=trace["citation"],
        )

    # ---------- Concentration: largest GRE issuer (constraint 5 lever #2) ----------

    def gre_figure(self) -> Figure:
        grouping = self.config["gre_concentration"]["grouping"]
        totals: dict[str, Decimal] = {}
        rep_node: dict[str, str] = {}  # group_key -> a node id usable in the trace

        for p in self.all_positions():
            issuer = self.issuer_of_position(p["id"])
            if not issuer or issuer["issuer_type"] != "GRE":
                continue
            if grouping == "parent" and issuer.get("parent_issuer"):
                key = "Issuer:" + issuer["parent_issuer"].lower().replace(" ", "_")
            else:
                key = issuer["id"]
            totals[key] = totals.get(key, Decimal(0)) + dec(p["market_value_sgd"])
            rep_node[key] = key

        largest_key, largest_amount = max(totals.items(), key=lambda kv: kv[1])
        value_pct = self.pct_of_nav(largest_amount)

        node = self.store.node("Concentration:gre")
        max_pct = node["attrs"]["max_pct"]
        status = "BREACH" if value_pct > max_pct else ("AT LIMIT" if value_pct == max_pct else "OK")
        util = value_pct / Decimal(max_pct) * 100

        trace = self.store.trace_path([rep_node[largest_key], "Concentration:gre"], ["SUBJECT_TO_CAP"])
        return Figure(
            figure="largest_gre_issuer",
            label="Largest GRE issuer",
            section="Concentration",
            value=format_percent(value_pct, self.places),
            raw_value=float(value_pct),
            limit=f"max {max_pct}%",
            utilization=format_utilization(util, self.util_fmt, self.places),
            status=status,
            graph_path=trace["graph_path"],
            citation=trace["citation"],
        )

    # ---------- Liquidity ----------

    def liquidity_figure(self) -> Figure:
        liquid_classes = [
            "AssetClass:singapore_government_securities",
            "AssetClass:mas_bills",
            "AssetClass:cash_and_cash_equivalents",
        ]
        amount = Decimal(0)
        for ac_id in liquid_classes:
            for p in self.positions_of_asset_class(ac_id):
                amount += dec(p["market_value_sgd"])
        value_pct = self.pct_of_nav(amount)

        node = self.store.node("Aggregate:liquid_assets")
        min_pct = node["attrs"]["min_pct"]
        status = "BREACH" if value_pct < min_pct else "OK"
        util = value_pct / Decimal(min_pct) * 100 if status == "OK" else None

        for src in liquid_classes:
            if not self.store.g.has_edge(src, "Aggregate:liquid_assets", key="CONTRIBUTES_TO"):
                raise GraphIntegrityError(f"Missing CONTRIBUTES_TO edge {src} -> Aggregate:liquid_assets")
        trace = self.store.trace_path(["Aggregate:liquid_assets"], [])
        return Figure(
            figure="liquid_assets_ratio",
            label="Liquid assets ratio",
            section="Liquidity",
            value=format_percent(value_pct, self.places),
            raw_value=float(value_pct),
            limit=f"min {min_pct}%",
            utilization=format_utilization(util, self.util_fmt, self.places) if util is not None else "n/a",
            status=status,
            graph_path=trace["graph_path"],
            citation=trace["citation"],
        )

    # ---------- Market risk: duration, DV01 ----------

    def duration_figure(self) -> Figure:
        weighted = Decimal(0)
        for p in self.all_positions():
            weighted += dec(p["market_value_sgd"]) * dec(p["modified_duration"])
        duration = weighted / self.nav()

        node = self.store.node("RiskMetric:modified_duration")
        lo, hi = node["attrs"]["min"], node["attrs"]["max"]
        status = "OK" if lo <= duration <= hi else "BREACH"

        trace = self.store.trace_path(["RiskMetric:modified_duration"], [])
        return Figure(
            figure="portfolio_modified_duration",
            label="Portfolio modified duration",
            section="Market risk",
            value=f"{round_pct(duration, 2)} yrs",
            raw_value=float(duration),
            limit=f"{lo}\u2013{hi} yrs",
            utilization="n/a",  
            status=status,
            graph_path=trace["graph_path"],
            citation=trace["citation"],
        )

    def dv01_figure(self) -> Figure:
        weighted = Decimal(0)
        for p in self.all_positions():
            weighted += dec(p["market_value_sgd"]) * dec(p["modified_duration"])
        dv01 = weighted * Decimal("0.0001")

        node = self.store.node("RiskMetric:dv01")
        max_val = node["attrs"]["max"]
        status = "BREACH" if dv01 > max_val else ("AT LIMIT" if dv01 == max_val else "OK")
        util_pct = dv01 / Decimal(max_val) * 100

        trace = self.store.trace_path(["RiskMetric:dv01"], [])
        return Figure(
            figure="portfolio_dv01",
            label="Portfolio DV01",
            section="Market risk",
            value=format_money(dv01),
            raw_value=float(dv01),
            limit=f"max {max_val:,}",
            utilization=format_utilization(util_pct, self.util_fmt, self.places),
            status=status,
            graph_path=trace["graph_path"],
            citation=trace["citation"],
        )

    # ---------- run everything ----------

    def compute_all(self) -> list[Figure]:
        figures: list[Figure] = []
        figures.extend(self.allocation_figures())

        single_builders = [
            self.non_ig_figure, self.single_issuer_figure, self.gre_figure,
            self.liquidity_figure, self.duration_figure, self.dv01_figure,
        ]
        for build in single_builders:
            try:
                figures.append(build())
            except GraphIntegrityError as e:
                figures.append(Figure(
                    figure=build.__name__,
                    label=build.__name__,
                    section="ERROR",
                    value="", raw_value=None, limit="", utilization="",
                    status="ERROR",
                    graph_path="", citation={},
                    error=str(e),
                ))
        return figures
