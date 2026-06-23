from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any

import openpyxl

from src.computation.figures import Figure
from src.narrative.narrator import firewall_check as _firewall_check

NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")


def _first_number(s: str) -> float | None:
    if not s or s == "n/a":
        return None
    m = NUM_RE.search(s.replace(",", ""))
    return float(m.group()) if m else None


# def load_answer_key(path: Path) -> dict[str, dict[str, str]]:
#     wb = openpyxl.load_workbook(path, data_only=True)
#     ws = wb.active
#     header = [c.value for c in ws[1]]
#     col = {name: idx for idx, name in enumerate(header)}
#     out = {}
#     for row in ws.iter_rows(min_row=2, values_only=True):
#         if row[col["Metric"]] is None:
#             continue
#         out[row[col["Metric"]]] = {
#             "value": row[col["Value"]],
#             "limit": row[col["Limit"]],
#             "utilization": row[col["Utilization"]],
#             "status": row[col["Status"]],
#         }
#     return out
def load_answer_key(path: Path) -> dict[str, dict[str, str]]:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active
    if ws is None:
        raise ValueError(f"Workbook {path} has no active worksheet")

    header = [c.value for c in ws[1]]
    col = {name: idx for idx, name in enumerate(header)}
    out = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[col["Metric"]] is None:
            continue
        out[row[col["Metric"]]] = {
            "value": row[col["Value"]],
            "limit": row[col["Limit"]],
            "utilization": row[col["Utilization"]],
            "status": row[col["Status"]],
        }
    return out

FIRM_B_VALUE_OVERRIDES = {
    "Aggregate non-IG exposure": {"value": "21.0%", "status": "BREACH"},
    "Largest GRE issuer": {"value": "13.0%", "status": "BREACH"},
}


# def derive_expected_firm_b(firm_a_key: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
#     expected = {}
#     for label, row in firm_a_key.items():
#         new_row = dict(row)
#         if label in FIRM_B_VALUE_OVERRIDES:
#             new_row.update(FIRM_B_VALUE_OVERRIDES[label])
#         # House convention #3: utilization always reformatted to truncated bps.
#         util = new_row["utilization"]
#         if util and util != "n/a":
#             pct = _first_number(util)
#             new_row["utilization"] = f"{int(pct * 100)} bps"
#         expected[label] = new_row
#     return expected
def derive_expected_firm_b(firm_a_key: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    expected = {}
    for label, row in firm_a_key.items():
        new_row = dict(row)
        if label in FIRM_B_VALUE_OVERRIDES:
            new_row.update(FIRM_B_VALUE_OVERRIDES[label])
        # House convention #3: utilization always reformatted to truncated bps.
        util = new_row["utilization"]
        if util and util != "n/a":
            pct = _first_number(util)
            if pct is not None:
                new_row["utilization"] = f"{int(pct * 100)} bps"
        expected[label] = new_row
    return expected

LABEL_OF = { 
    "allocation_singapore_government_securities": "Singapore Government Securities",
    "allocation_mas_bills": "MAS Bills",
    "allocation_investment_grade_corporate_bonds": "Investment Grade Corporate Bonds",
    "allocation_high_yield_bonds": "High Yield Bonds",
    "allocation_foreign_currency_bonds_hedged": "Foreign Currency Bonds (hedged)",
    "allocation_structured_credit_abs_mbs": "Structured Credit (ABS/MBS)",
    "allocation_cash_and_cash_equivalents": "Cash & Cash Equivalents",
    "aggregate_non_ig_exposure": "Aggregate non-IG exposure",
    "largest_single_corporate_issuer": "Largest single corporate issuer",
    "largest_gre_issuer": "Largest GRE issuer",
    "liquid_assets_ratio": "Liquid assets ratio",
    "portfolio_modified_duration": "Portfolio modified duration",
    "portfolio_dv01": "Portfolio DV01",
}


def reconcile_to_answer_key(figures: list[Figure], expected: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    rows = []
    for f in figures:
        label = LABEL_OF.get(f.figure, f.label)
        exp = expected.get(label)
        if exp is None:
            rows.append({"metric": label, "result": "NO_ANSWER_KEY_ROW"})
            continue
        if f.status == "ERROR":
            rows.append({"metric": label, "result": "FAIL", "reason": f"untraceable: {f.error}"})
            continue

        value_match = f.value == exp["value"]
        status_match = f.status == exp["status"]
        computed_num = _first_number(f.value)
        expected_num = _first_number(exp["value"])
        delta = (
            round(computed_num - expected_num, 4)
            if computed_num is not None and expected_num is not None
            else None
        )
        rows.append({
            "metric": label,
            "computed_value": f.value, "expected_value": exp["value"], "value_match": value_match,
            "computed_status": f.status, "expected_status": exp["status"], "status_match": status_match,
            "delta": delta,
            "result": "PASS" if (value_match and status_match) else "FAIL",
        })
    return rows


def traceability_check(figures: list[Figure]) -> list[dict[str, Any]]:
    rows = []
    for f in figures:
        ok = f.status != "ERROR" and bool(f.graph_path) and bool(f.citation.get("source_doc"))
        rows.append({
            "figure": f.figure,
            "graph_path": f.graph_path or None,
            "citation": f.citation or None,
            "result": "PASS" if ok else "FAIL",
        })
    return rows


def firewall_check_report(narrative_text: str, figures: list[Figure]) -> dict[str, Any]:
    return _firewall_check(narrative_text, figures)


def print_report(recon_rows, trace_rows, firewall_result) -> None:
    print("\n=== Reconciliation vs answer key ===")
    for r in recon_rows:
        if r["result"] == "NO_ANSWER_KEY_ROW":
            print(f"  ? {r['metric']:<40} no answer-key row")
            continue
        mark = "PASS" if r["result"] == "PASS" else "FAIL"
        print(f"  [{mark}] {r['metric']:<40} computed={r.get('computed_value'):<10} "
              f"expected={r.get('expected_value'):<10} status={r.get('computed_status')}/"
              f"{r.get('expected_status')} delta={r.get('delta')}")

    print("\n=== Traceability check (figure -> graph path -> source) ===")
    for r in trace_rows:
        print(f"  [{r['result']}] {r['figure']:<35} {r['graph_path'] or 'NO PATH'}")

    print("\n=== No-LLM-numbers firewall check ===")
    status = "PASS" if firewall_result["passed"] else "FAIL"
    print(f"  [{status}] narrative introduced "
          f"{len(firewall_result['unexplained_numbers'])} number(s) not present in computed output")
    if firewall_result["unexplained_numbers"]:
        print(f"        unexplained: {firewall_result['unexplained_numbers']}")


def save_report(path: Path, recon_rows, trace_rows, firewall_result) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "reconciliation": recon_rows,
        "traceability": trace_rows,
        "firewall_check": firewall_result,
    }, indent=2, default=str))
