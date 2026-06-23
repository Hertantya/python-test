from __future__ import annotations
import shutil
from pathlib import Path

from src.graph.store import GraphStore
from src.audit.audit_log import AuditLog


def summarize_for_review(store: GraphStore) -> list[dict]:
    needs_review = []
    for nid, data in store.g.nodes(data=True):
        conf = data["provenance"]["extraction_confidence"]
        if conf < 1.0:
            needs_review.append({
                "id": nid,
                "type": data["node_type"],
                "confidence": conf,
                "summary": data["provenance"]["passage_summary"],
            })
    return needs_review


def run_review(repo_root: Path, auto_approve: bool = False, reviewer: str = "unspecified") -> bool:
    draft_path = repo_root / "data" / "graph" / "draft_graph.json"
    approved_path = repo_root / "data" / "graph" / "approved_graph.json"

    if not draft_path.exists():
        print("No draft graph found. Run `python run.py extract` first.")
        return False

    store = GraphStore.from_json(draft_path)
    items = summarize_for_review(store)

    print(f"Draft graph: {store.g.number_of_nodes()} nodes, {store.g.number_of_edges()} edges.")
    print(f"{len(items)} node(s) below confidence 1.0, routed to human review:")
    for it in items:
        print(f"  - [{it['confidence']:.2f}] {it['type']:<12} {it['id']:<45} {it['summary']}")

    if not auto_approve:
        ans = input("\nApprove this graph for use in computation? [y/N]: ").strip().lower()
        if ans != "y":
            print("Not approved. approved_graph.json was not written.")
            return False

    shutil.copy(draft_path, approved_path)
    print(f"\nApproved. Wrote {approved_path}")

    log = AuditLog(repo_root / "data" / "audit" / "audit_log.db")
    log.log_event(
        event_type="graph_review_approved",
        trigger="human reviewer confirmed draft graph",
        data={
            "reviewer": reviewer,
            "nodes": store.g.number_of_nodes(),
            "edges": store.g.number_of_edges(),
            "items_reviewed_below_full_confidence": len(items),
        },
        retention_years=7,
    )
    return True


if __name__ == "__main__":
    repo_root = Path(__file__).resolve().parents[2]
    run_review(repo_root)
