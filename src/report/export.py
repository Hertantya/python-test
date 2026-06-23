
from __future__ import annotations
from os import path
from pathlib import Path
from typing import cast

import openpyxl
from openpyxl.cell.cell import Cell

from src.computation.figures import Figure

LABEL_TO_FIGURE_PREFIX = {
    "Singapore Government Securities": "allocation_singapore_government_securities",
    "MAS Bills": "allocation_mas_bills",
    "Investment Grade Corporate Bonds": "allocation_investment_grade_corporate_bonds",
    "High Yield Bonds": "allocation_high_yield_bonds",
    "Foreign Currency Bonds (hedged)": "allocation_foreign_currency_bonds_hedged",
    "Structured Credit (ABS/MBS)": "allocation_structured_credit_abs_mbs",
    "Cash & Cash Equivalents": "allocation_cash_and_cash_equivalents",
    "Aggregate non-IG exposure": "aggregate_non_ig_exposure",
    "Largest single corporate issuer": "largest_single_corporate_issuer",
    "Largest GRE issuer": "largest_gre_issuer",
    "Liquid assets ratio": "liquid_assets_ratio",
    "Portfolio modified duration": "portfolio_modified_duration",
    "Portfolio DV01": "portfolio_dv01",
}


# def export_report(template_path: Path, figures: list[Figure], out_path: Path) -> None:
#     by_slug = {f.figure: f for f in figures}
#     wb = openpyxl.load_workbook(template_path)
#     ws = wb.active
#     if ws is None:
#         raise ValueError(f"Workbook {path} has no active worksheet")

#     header = [c.value for c in ws[1]]
#     col = {name: idx + 1 for idx, name in enumerate(header)}

#     for row in ws.iter_rows(min_row=2):
#         metric_cell = row[col["Metric"] - 1]
#         slug = LABEL_TO_FIGURE_PREFIX.get(metric_cell.value)
#         fig = by_slug.get(slug) if slug else None
#         if fig is None:
#             continue
#         row[col["Value"] - 1].value = fig.value if fig.status != "ERROR" else f"ERROR: {fig.error}"
#         row[col["Limit"] - 1].value = fig.limit
#         row[col["Utilization"] - 1].value = fig.utilization
#         row[col["Status"] - 1].value = fig.status
#         row[col["Source (graph path → doc/page)"] - 1].value = (
#             f"{fig.graph_path}  |  {fig.citation.get('source_doc','')} p.{fig.citation.get('page','')} "
#             f"({fig.citation.get('chunk_id','')})"
#             if fig.status != "ERROR" else "UNTRACEABLE - not emitted"
#         )

#     out_path.parent.mkdir(parents=True, exist_ok=True)
#     wb.save(out_path)
def export_report(template_path: Path, figures: list[Figure], out_path: Path) -> None:
    by_slug = {f.figure: f for f in figures}
    wb = openpyxl.load_workbook(template_path)
    ws = wb.active
    if ws is None:
        raise ValueError(f"Workbook {template_path} has no active worksheet")

    header = [c.value for c in ws[1]]
    col = {name: idx + 1 for idx, name in enumerate(header)}

    for row_idx in range(2, ws.max_row + 1):
        metric_value = ws.cell(row=row_idx, column=col["Metric"]).value
        slug = LABEL_TO_FIGURE_PREFIX.get(metric_value) if isinstance(metric_value, str) else None
        fig = by_slug.get(slug) if slug else None
        if fig is None:
            continue

        cast(Cell, ws.cell(row=row_idx, column=col["Value"])).value = (
            fig.value if fig.status != "ERROR" else f"ERROR: {fig.error}"
        )
        cast(Cell, ws.cell(row=row_idx, column=col["Limit"])).value = fig.limit
        cast(Cell, ws.cell(row=row_idx, column=col["Utilization"])).value = fig.utilization
        cast(Cell, ws.cell(row=row_idx, column=col["Status"])).value = fig.status
        cast(Cell, ws.cell(row=row_idx, column=col["Source (graph path → doc/page)"])).value = (
            f"{fig.graph_path}  |  {fig.citation.get('source_doc','')} p.{fig.citation.get('page','')} "
            f"({fig.citation.get('chunk_id','')})"
            if fig.status != "ERROR" else "UNTRACEABLE - not emitted"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)