
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN
from typing import Optional, Any


@dataclass
class Figure:
    figure: str                     
    label: str                      
    section: str                    
    value: str                      
    raw_value: Optional[float]      
    limit: str                      
    utilization: str                
    status: str                     
    graph_path: str
    citation: dict[str, Any]
    error: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def dec(x: float) -> Decimal:
    return Decimal(str(x))


def round_pct(value: Decimal, places: int = 1) -> Decimal:
    quant = Decimal("1").scaleb(-places)
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def format_percent(value: Decimal, places: int = 1) -> str:
    return f"{round_pct(value, places)}%"


def format_money(value: Decimal) -> str:
    rounded = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"SGD {int(rounded):,} / bp"


def format_utilization(value_pct: Decimal, fmt: str, places: int = 1) -> str:
    """value_pct is already a percentage (e.g. Decimal('58.333333'))."""
    if fmt == "percent_1dp":
        return format_percent(value_pct, places)
    if fmt == "truncated_bps":
        bps = (value_pct * Decimal(100)).to_integral_value(rounding=ROUND_DOWN)
        return f"{int(bps)} bps"
    raise ValueError(f"Unknown utilization_format: {fmt}")
