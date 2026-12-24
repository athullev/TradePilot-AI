"""
Execution risk controls: configurable limits, kill switch and position
sizing from actual broker specifications.

Sizing never assumes tick value or contract size: it uses MT5's
``trade_tick_size`` and ``trade_tick_value_loss`` (or ``trade_tick_value``)
for the symbol. If either is missing or not positive, sizing is refused.
Volume is rounded DOWN to the broker's volume step; if that is below the
broker minimum the trade is refused (never rounded up to more risk).
"""

import math
from datetime import datetime, timezone
from typing import Optional

from services import trading_store


DEFAULT_RISK_SETTINGS = {
    "risk_per_trade_percent": 0.5,
    "max_risk_per_trade_percent": 2.0,
    "max_daily_loss_percent": 2.0,
    "max_drawdown_percent": 5.0,
    "max_open_positions": 3,
    "max_positions_per_symbol": 1,
    "max_spread_to_stop_ratio": 0.10,
    "max_slippage_points": 20,
    "max_quote_age_seconds": 10,
    "minimum_reward_risk": 1.5,
    "reward_risk_target": 2.0,
    "margin_usage_limit": 0.9,
    "allowed_hours_utc": None,
}

LIMITS = {
    "risk_per_trade_percent": (0.01, 2.0),
    "max_risk_per_trade_percent": (0.01, 2.0),
    "max_daily_loss_percent": (0.1, 10.0),
    "max_drawdown_percent": (0.5, 30.0),
    "max_open_positions": (1, 20),
    "max_positions_per_symbol": (1, 5),
    "max_spread_to_stop_ratio": (0.01, 0.5),
    "max_slippage_points": (0, 1000),
    "max_quote_age_seconds": (1, 60),
    "minimum_reward_risk": (0.5, 10.0),
    "reward_risk_target": (0.5, 10.0),
    "margin_usage_limit": (0.1, 0.95),
}


class RiskRejection(ValueError):
    """A trade was refused by a risk control."""


def get_risk_settings() -> dict:
    stored = trading_store.get_setting("risk_settings", {}) or {}
    return {**DEFAULT_RISK_SETTINGS, **stored}


def update_risk_settings(changes: dict) -> dict:
    current = get_risk_settings()
    for key, value in changes.items():
        if key not in DEFAULT_RISK_SETTINGS:
            raise ValueError(f"Unknown risk setting {key}.")
        if key == "allowed_hours_utc":
            if value is not None:
                if (not isinstance(value, (list, tuple)) or len(value) != 2
                        or not all(isinstance(h, int) and 0 <= h <= 24 for h in value) or value[0] == value[1]):
                    raise ValueError("allowed_hours_utc must be null or [start_hour, end_hour] with 0-24.")
                value = list(value)
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{key} must be a number.")
            low, high = LIMITS[key]
            if not low <= value <= high:
                raise ValueError(f"{key} must be between {low} and {high}.")
        current[key] = value
    if current["risk_per_trade_percent"] > current["max_risk_per_trade_percent"]:
        raise ValueError("risk_per_trade_percent cannot exceed max_risk_per_trade_percent.")
    trading_store.set_setting("risk_settings", {k: current[k] for k in DEFAULT_RISK_SETTINGS})
    return current


# ---------------- kill switch ----------------

def kill_switch_state() -> dict:
    return trading_store.get_setting("kill_switch", {"active": False, "reason": None, "changed_at": None})


def set_kill_switch(active: bool, reason: str) -> dict:
    state = {"active": bool(active), "reason": reason, "changed_at": datetime.now(timezone.utc).isoformat()}
    trading_store.set_setting("kill_switch", state)
    return state


# ---------------- sizing ----------------

def size_position(*, equity: float, risk_percent: float, entry: float, stop: float, spec: dict) -> dict:
    tick_size = spec.get("trade_tick_size")
    tick_value = spec.get("trade_tick_value_loss") or spec.get("trade_tick_value")
    step = spec.get("volume_step")
    vmin, vmax = spec.get("volume_min"), spec.get("volume_max")

    missing = [name for name, value in (("trade_tick_size", tick_size), ("tick value", tick_value),
                                        ("volume_step", step), ("volume_min", vmin), ("volume_max", vmax))
               if not value or value <= 0]
    if missing:
        raise RiskRejection(f"Broker specification missing or invalid: {', '.join(missing)}. Execution blocked.")
    if equity is None or equity <= 0:
        raise RiskRejection("Account equity unavailable. Execution blocked.")

    distance = abs(entry - stop)
    if distance <= 0:
        raise RiskRejection("Stop loss must differ from entry.")

    risk_money = equity * risk_percent / 100
    loss_per_lot = distance / tick_size * tick_value
    raw = risk_money / loss_per_lot
    steps = math.floor(round(raw / step, 9))
    volume = round(steps * step, 8)
    if volume < vmin:
        raise RiskRejection(
            f"Position size {raw:.4f} lots is below the broker minimum {vmin} for this stop distance "
            "and risk; refused rather than rounded up."
        )
    volume = min(volume, vmax)
    return {
        "volume": volume,
        "risk_money": round(risk_money, 2),
        "loss_per_lot": round(loss_per_lot, 6),
        "actual_risk_money": round(volume * loss_per_lot, 2),
        "actual_risk_percent": round(volume * loss_per_lot / equity * 100, 4),
        "stop_distance": distance,
        "inputs": {"tick_size": tick_size, "tick_value_loss": tick_value, "volume_step": step,
                   "volume_min": vmin, "volume_max": vmax, "equity": equity},
    }


def normalise_price(price: float, tick_size: float, digits: Optional[int]) -> float:
    ticks = round(price / tick_size)
    value = ticks * tick_size
    return round(value, digits if digits is not None else 10)


def within_allowed_hours(settings: dict, now: datetime) -> bool:
    window = settings.get("allowed_hours_utc")
    if not window:
        return True
    start, end = window
    hour = now.hour
    return start <= hour < end if start < end else (hour >= start or hour < end)
