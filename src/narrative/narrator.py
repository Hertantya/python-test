from __future__ import annotations
import os
import re
from typing import Any
from anthropic.types import TextBlock

from src.computation.figures import Figure

NUMBER_RE = re.compile(r"\d[\d,]*\.?\d*")


def _allowed_numbers(figures: list[Figure]) -> set[str]:
    """Every numeric substring that legitimately appears in computed output.
    The narrative is allowed to repeat these and nothing else."""
    allowed: set[str] = set()
    for f in figures:
        for field_value in (f.value, f.limit, f.utilization):
            for m in NUMBER_RE.findall(field_value or ""):
                allowed.add(m.replace(",", ""))
    return allowed


def build_prompt(figures: list[Figure], firm_name: str) -> str:
    lines = [f"You are writing the narrative commentary section of a regulatory "
             f"compliance report for {firm_name}, covering the Meridian Fixed Income Fund.",
             "",
             "Below is the COMPLETE, ALREADY-COMPUTED set of figures. You may discuss, "
             "interpret, and contextualize them in prose. You MUST NOT introduce, "
             "calculate, round, or alter any number that is not already present in this list. "
             "If you need to refer to a figure, copy its value exactly as given.",
             ""]
    for f in figures:
        lines.append(f"- {f.label}: value={f.value}, limit={f.limit}, "
                      f"utilization={f.utilization}, status={f.status}")
    lines.append("")
    lines.append("Write 2-3 short paragraphs of narrative commentary. No new numbers.")
    return "\n".join(lines)


def generate_narrative(figures: list[Figure], firm_name: str) -> tuple[str, str]:
    """Returns (narrative_text, method) where method is 'llm' or 'template_fallback'."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    prompt = build_prompt(figures, firm_name)

    if api_key:
        try:
            import anthropic  # type: ignore
            client = anthropic.Anthropic(api_key=api_key)
            resp = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=600,
                messages=[{"role": "user", "content": prompt}],
            )
            # text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            text = "".join(b.text for b in resp.content if isinstance(b, TextBlock))
            return text, "llm"
        except Exception as e:  # pragma: no cover - network/key issues
            return (
                f"[narrative generation failed, falling back to template: {e}]\n"
                + _template_narrative(figures, firm_name),
                "template_fallback",
            )

    return _template_narrative(figures, firm_name), "template_fallback"


def _template_narrative(figures: list[Figure], firm_name: str) -> str:
    breaches = [f for f in figures if f.status == "BREACH"]
    at_limit = [f for f in figures if f.status == "AT LIMIT"]
    lines = [
        f"This report presents the period-end compliance position for the Meridian "
        f"Fixed Income Fund under {firm_name}'s reporting method.",
    ]
    if breaches:
        names = ", ".join(f"{f.label} ({f.value} vs limit {f.limit})" for f in breaches)
        lines.append(f"The following metrics are in breach of their guideline limits: {names}. "
                      f"These require escalation to the Risk & Compliance Committee per the "
                      f"guidelines' breach reporting requirements.")
    else:
        lines.append("No metrics are currently in breach of their guideline limits.")
    if at_limit:
        names = ", ".join(f"{f.label} ({f.value})" for f in at_limit)
        lines.append(f"The following metrics are exactly at their cap and warrant close "
                      f"monitoring ahead of the next reporting period: {names}.")
    return "\n\n".join(lines)


def firewall_check(narrative_text: str, figures: list[Figure]) -> dict[str, Any]:
    """Returns {'passed': bool, 'unexplained_numbers': [...], 'checked_numbers': [...]}"""
    allowed = _allowed_numbers(figures)
    found = {m.replace(",", "") for m in NUMBER_RE.findall(narrative_text)}
    unexplained = sorted(n for n in found if n not in allowed and n != "")
    return {
        "passed": len(unexplained) == 0,
        "unexplained_numbers": unexplained,
        "checked_numbers": sorted(found),
        "allowed_numbers": sorted(allowed),
    }
