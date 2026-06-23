from __future__ import annotations
import argparse
import hashlib
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT))

from src.extraction.build_draft_graph import build_draft_graph, main as extract_main
from src.extraction.review_gate import run_review
from src.graph.store import GraphStore
from src.computation.engine import ComputationEngine
from src.narrative.narrator import generate_narrative
from src.report.export import export_report
from src.audit.audit_log import AuditLog
from src.reconcile import reconcile as recon


def load_config(firm: str) -> dict:
    path = REPO_ROOT / "config" / f"firm_{firm.lower()}.yaml"
    return yaml.safe_load(path.read_text())


def cmd_extract(args):
    extract_main()


def cmd_review(args):
    run_review(REPO_ROOT, auto_approve=args.yes, reviewer=args.reviewer)


def cmd_run(args):
    approved_path = REPO_ROOT / "data" / "graph" / "approved_graph.json"
    if not approved_path.exists():
        print("No approved graph found. Run `python run.py extract` then `python run.py review` first.")
        sys.exit(1)

    config = load_config(args.firm)
    log = AuditLog(REPO_ROOT / "data" / "audit" / "audit_log.db")

    config_path = REPO_ROOT / "config" / f"firm_{args.firm.lower()}.yaml"
    config_hash = hashlib.sha256(config_path.read_bytes()).hexdigest()[:16]
    log.log_event(
        event_type="configuration_selected",
        trigger=f"run --firm {args.firm}",
        data={"firm": config["firm_name"], "config_path": str(config_path), "config_sha256_16": config_hash},
        retention_years=7,
    )

    store = GraphStore.from_json(approved_path)
    engine = ComputationEngine(store, config)
    figures = engine.compute_all()

    log.log_event(
        event_type="figures_computed",
        trigger=f"run --firm {args.firm}",
        data={"firm": config["firm_name"], "figure_count": len(figures),
              "error_count": sum(1 for f in figures if f.status == "ERROR")},
        retention_years=7,
    )

    narrative, method = generate_narrative(figures, config["firm_name"])
    narrative_path = REPO_ROOT / "data" / "output" / f"narrative_{args.firm.lower()}.txt"
    narrative_path.parent.mkdir(parents=True, exist_ok=True)
    narrative_path.write_text(narrative)
    log.log_event(
        event_type="narrative_generated",
        trigger=f"run --firm {args.firm}",
        data={"method": method, "chars": len(narrative)},
        retention_years=7,
    )

    out_path = REPO_ROOT / "data" / "output" / f"report_{args.firm.lower()}.xlsx"
    export_report(REPO_ROOT / "sample_docs" / "report_template.xlsx", figures, out_path)
    log.log_event(
        event_type="report_exported",
        trigger=f"run --firm {args.firm}",
        data={"firm": config["firm_name"], "path": str(out_path)},
        retention_years=10,
    )

    print(f"Computed {len(figures)} figures for {config['firm_name']}.")
    for f in figures:
        print(f"  {f.label:<40} {f.value:>14}  limit={f.limit:<14} util={f.utilization:<10} status={f.status}")
    print(f"\nNarrative ({method}) -> {narrative_path}")
    print(f"Report -> {out_path}")


def cmd_reconcile(args):
    config = load_config(args.firm)
    approved_path = REPO_ROOT / "data" / "graph" / "approved_graph.json"
    store = GraphStore.from_json(approved_path)
    engine = ComputationEngine(store, config)
    figures = engine.compute_all()

    answer_key_a = recon.load_answer_key(REPO_ROOT / "sample_docs" / "firm_A_answer_key.xlsx")
    if args.firm.upper() == "A":
        expected = answer_key_a
    else:
        expected = recon.derive_expected_firm_b(answer_key_a)

    narrative_path = REPO_ROOT / "data" / "output" / f"narrative_{args.firm.lower()}.txt"
    narrative_text = narrative_path.read_text() if narrative_path.exists() else ""

    recon_rows = recon.reconcile_to_answer_key(figures, expected)
    trace_rows = recon.traceability_check(figures)
    firewall_result = recon.firewall_check_report(narrative_text, figures)

    recon.print_report(recon_rows, trace_rows, firewall_result)

    out_path = REPO_ROOT / "data" / "output" / f"reconciliation_{args.firm.lower()}.json"
    recon.save_report(out_path, recon_rows, trace_rows, firewall_result)
    print(f"\nSaved -> {out_path}")

    log = AuditLog(REPO_ROOT / "data" / "audit" / "audit_log.db")
    log.log_event(
        event_type="reconciliation_run",
        trigger=f"reconcile --firm {args.firm}",
        data={
            "firm": config["firm_name"],
            "pass_count": sum(1 for r in recon_rows if r.get("result") == "PASS"),
            "fail_count": sum(1 for r in recon_rows if r.get("result") == "FAIL"),
            "firewall_passed": firewall_result["passed"],
        },
        retention_years=7,
    )


def cmd_audit_log(args):
    log = AuditLog(REPO_ROOT / "data" / "audit" / "audit_log.db")
    for e in log.all_events():
        print(f"[{e['id']:>3}] {e['ts']}  {e['event_type']:<24} {e['trigger']}")
        print(f"      {e['data']}")


def main():
    parser = argparse.ArgumentParser(description="InterOpera audit report engine")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("extract", help="Build the draft knowledge graph from sample_docs/")

    p_review = sub.add_parser("review", help="Human review gate: approve draft graph")
    p_review.add_argument("--yes", action="store_true", help="Auto-approve without prompting (for CI)")
    p_review.add_argument("--reviewer", default="unspecified")

    p_run = sub.add_parser("run", help="Compute figures, write narrative, export report")
    p_run.add_argument("--firm", choices=["A", "B"], required=True)

    p_recon = sub.add_parser("reconcile", help="Phase 5: reconcile + traceability + firewall check")
    p_recon.add_argument("--firm", choices=["A", "B"], required=True)

    sub.add_parser("audit-log", help="Print the append-only audit trail")

    args = parser.parse_args()
    {
        "extract": cmd_extract,
        "review": cmd_review,
        "run": cmd_run,
        "reconcile": cmd_reconcile,
        "audit-log": cmd_audit_log,
    }[args.command](args)


if __name__ == "__main__":
    main()
