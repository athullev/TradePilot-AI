"""
Single definition of "near VAH" and "near VAL".

Used by the strategy engine, the strategy integration and (through the
integration's confirmations) the signal scorer, so every component
always agrees.

Rule: with width = VAH - VAL and band = tolerance * width,

    near VAH  <=>  |price - VAH| <= band
    near VAL  <=>  |price - VAL| <= band

i.e. the band extends on BOTH sides of each level, so a probe just
outside the value area counts as near the level it is probing.

The result is exclusive: if both conditions hold (only possible when
2 * band >= width), the level closer to price wins; an exact tie means
neither, because the direction would be ambiguous.
"""

from dataclasses import dataclass
from math import isfinite
from typing import Optional

DEFAULT_VALUE_AREA_TOLERANCE = 0.10


@dataclass(frozen=True)
class ValueAreaProximity:
    near_vah: bool
    near_val: bool
    band: float
    distance_to_vah: float
    distance_to_val: float

    @property
    def side(self) -> Optional[str]:
        if self.near_vah:
            return "vah"
        if self.near_val:
            return "val"
        return None


def _finite(value, name):
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not isfinite(value)
    ):
        raise ValueError(f"{name} must be a finite number.")
    return float(value)


def value_area_proximity(
    current_price,
    vah,
    val,
    tolerance: float = DEFAULT_VALUE_AREA_TOLERANCE,
) -> ValueAreaProximity:
    price = _finite(current_price, "Current price")
    vah = _finite(vah, "VAH")
    val = _finite(val, "VAL")
    tolerance = _finite(tolerance, "Value area tolerance")

    if tolerance < 0:
        raise ValueError("Value area tolerance cannot be negative.")

    if vah < val:
        raise ValueError("VAH cannot be below VAL.")

    band = (vah - val) * tolerance
    distance_to_vah = abs(price - vah)
    distance_to_val = abs(price - val)

    near_vah = distance_to_vah <= band
    near_val = distance_to_val <= band

    if near_vah and near_val:
        if distance_to_vah < distance_to_val:
            near_val = False
        elif distance_to_val < distance_to_vah:
            near_vah = False
        else:
            near_vah = near_val = False

    return ValueAreaProximity(
        near_vah=near_vah,
        near_val=near_val,
        band=band,
        distance_to_vah=distance_to_vah,
        distance_to_val=distance_to_val,
    )
