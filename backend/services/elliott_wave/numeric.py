"""
Numeric policy (D1).

- Broker prices arrive as floats. They are checked against the tick grid
  with a representation tolerance and converted to integer ticks. A price
  off the grid is a data-quality fault, never silently rescaled.
- Predicates compare integers and use cross multiplication for ratios.
- Projections are carried as ``Decimal`` and displayed raw and tick-rounded.
"""

from __future__ import annotations

import math
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, Decimal
from typing import Optional


GRID_TOLERANCE = 1e-6  # fraction of one tick allowed for float representation


class GridError(ValueError):
    """A price does not sit on the declared tick grid."""


def require_positive(value: float, name: str) -> float:
    if value is None or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number, got {value!r}.")
    return float(value)


def to_ticks(price: float, tick: float, *, tolerance: float = GRID_TOLERANCE) -> int:
    """Exact integer tick count for a price on the grid, else GridError."""
    if price is None or not math.isfinite(price):
        raise GridError(f"Non-finite price {price!r}.")
    require_positive(tick, "tick size")
    raw = Decimal(repr(float(price))) / Decimal(repr(float(tick)))
    nearest = raw.to_integral_value(rounding=ROUND_HALF_EVEN)
    if abs(raw - nearest) > Decimal(repr(tolerance)):
        raise GridError(f"Price {price} is not on the tick grid {tick}.")
    return int(nearest)


def to_ticks_lenient(price: float, tick: float) -> int:
    """Nearest tick (used only for bar envelopes after grid validation)."""
    raw = Decimal(repr(float(price))) / Decimal(repr(float(tick)))
    return int(raw.to_integral_value(rounding=ROUND_HALF_EVEN))


def ticks_to_decimal(ticks: int, tick: float) -> Decimal:
    return Decimal(int(ticks)) * Decimal(repr(float(tick)))


def decimal_str(value: Optional[Decimal], places: int = 10) -> Optional[str]:
    if value is None:
        return None
    text = format(value.quantize(Decimal(1).scaleb(-places)).normalize(), "f")
    return text


def round_to_tick(value: Decimal, tick: float, mode: str = "nearest") -> Decimal:
    step = Decimal(repr(float(tick)))
    units = value / step
    rounding = {"nearest": ROUND_HALF_EVEN, "down": ROUND_FLOOR, "up": ROUND_CEILING}[mode]
    return units.to_integral_value(rounding=rounding) * step


def digits_for_tick(tick: float) -> int:
    text = format(Decimal(repr(float(tick))).normalize(), "f")
    return len(text.split(".")[1]) if "." in text else 0


def sign(value) -> int:
    return (value > 0) - (value < 0)
