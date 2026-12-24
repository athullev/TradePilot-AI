"""
Unified signal pipeline and persistent lifecycle.

DETECTED -> CONFIRMED -> RISK_VALIDATED -> PUBLISHED -> EXECUTION_ELIGIBLE
-> EXECUTED / REJECTED -> MONITORED -> CLOSED -> ANALYSED

- DETECTED: an original StrategyEngine model reports a direction (e.g.
  price near a value-area extreme) but its confirmations are not met.
  Stored for the record, never published.
- CONFIRMED: the StrategyEngine model is ``eligible``, i.e. every one of
  its own confirmations passed. On instruments without genuine trade data
  this cannot happen, so nothing is ever published from quotes.
- RISK_VALIDATED / PUBLISHED / EXECUTION_ELIGIBLE: see risk_controls and
  execution_service.

Duplicate prevention: one row per ``dedupe_key`` (strategy, symbol,
direction, session date and the value-area level involved).

Entry/stop/target come from the documented TradePilot default risk
template below. The original strategy code defines no stop or target rule,
and none is claimed to come from source material.
"""

import json
from typing import Optional

from services import trading_store
from services.instruments import CFD_ANALYSIS_PARAMETERS


LIFECYCLE = (
    "DETECTED", "CONFIRMED", "RISK_VALIDATED", "PUBLISHED", "EXECUTION_ELIGIBLE",
    "EXECUTED", "REJECTED", "MONITORED", "CLOSED", "ANALYSED",
)
TRANSITIONS = {
    "DETECTED": {"CONFIRMED", "REJECTED"},
    "CONFIRMED": {"RISK_VALIDATED", "REJECTED"},
    "RISK_VALIDATED": {"PUBLISHED", "REJECTED"},
    "PUBLISHED": {"EXECUTION_ELIGIBLE", "REJECTED", "CLOSED"},
    "EXECUTION_ELIGIBLE": {"EXECUTED", "REJECTED"},
    "EXECUTED": {"MONITORED", "CLOSED"},
    "MONITORED": {"CLOSED"},
    "CLOSED": {"ANALYSED"},
    "REJECTED": {"ANALYSED"},
    "ANALYSED": set(),
}

MODEL_NAMES = {
    "mean_reversion": "Mean reversion (balance: fade value-area extreme)",
    "trend_following": "Trend following (imbalance: accepted breakout)",
    "momentum_squeeze": "Momentum squeeze (tape speed + large orders)",
}

RISK_TEMPLATE_NOTE = (
    "TradePilot default risk template (configurable, not from source "
    "material): mean reversion stops beyond the faded value-area extreme "
    "by the regime buffer and targets the POC; trend following stops back "
    "inside value by the buffer; trend and momentum targets use the "
    "configured reward-to-risk multiple."
)


class LifecycleError(ValueError):
    pass


def dedupe_key(strategy: str, symbol: str, direction: str, session_date: str, level) -> str:
    return f"{strategy}|{symbol}|{direction}|{session_date}|{level}"


def _load(row) -> dict:
    return trading_store.row_to_dict(row, ("confirmations", "reasons", "history"))


def get_signal(signal_id: int) -> Optional[dict]:
    with trading_store.connect() as db:
        row = db.execute("SELECT * FROM signals WHERE id = ?", (signal_id,)).fetchone()
    return _load(row) if row else None


def list_signals(limit: int = 100, symbol: Optional[str] = None, status: Optional[str] = None) -> list:
    query, args = "SELECT * FROM signals WHERE 1=1", []
    if symbol:
        query += " AND symbol = ?"; args.append(symbol)
    if status:
        query += " AND status = ?"; args.append(status)
    query += " ORDER BY id DESC LIMIT ?"; args.append(limit)
    with trading_store.connect() as db:
        return [_load(r) for r in db.execute(query, args).fetchall()]


def record_detection(fields: dict) -> tuple:
    """Insert a DETECTED signal. Returns (signal, created)."""
    now = trading_store.utc_now()
    history = [{"status": "DETECTED", "at": now, "note": "; ".join(fields.get("reasons") or [])}]
    with trading_store.connect() as db:
        existing = db.execute("SELECT * FROM signals WHERE dedupe_key = ?", (fields["dedupe_key"],)).fetchone()
        if existing:
            return _load(existing), False
        cursor = db.execute(
            "INSERT INTO signals(dedupe_key, strategy, symbol, direction, regime, model, status, entry, "
            "stop_loss, take_profit, data_source, confirmations, invalidation, reasons, history, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'DETECTED', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                fields["dedupe_key"], fields["strategy"], fields["symbol"], fields.get("direction"),
                fields.get("regime"), MODEL_NAMES.get(fields["strategy"], fields["strategy"]),
                fields.get("entry"), fields.get("stop_loss"), fields.get("take_profit"),
                fields.get("data_source"), json.dumps(fields.get("confirmations") or {}),
                fields.get("invalidation"), json.dumps(fields.get("reasons") or []),
                json.dumps(history), now, now,
            ),
        )
        signal_id = cursor.lastrowid
    return get_signal(signal_id), True


def transition(signal_id: int, new_status: str, note: str = "", **updates) -> dict:
    if new_status not in LIFECYCLE:
        raise LifecycleError(f"Unknown status {new_status}.")
    allowed = {"entry", "stop_loss", "take_profit", "volume", "risk_percent", "reward_risk", "reasons"}
    with trading_store.connect() as db:
        row = db.execute("SELECT * FROM signals WHERE id = ?", (signal_id,)).fetchone()
        if row is None:
            raise LifecycleError(f"Signal {signal_id} does not exist.")
        current = row["status"]
        if new_status not in TRANSITIONS[current]:
            raise LifecycleError(f"Cannot move signal {signal_id} from {current} to {new_status}.")
        history = json.loads(row["history"])
        now = trading_store.utc_now()
        history.append({"status": new_status, "at": now, "note": note})
        sets, args = ["status = ?", "history = ?", "updated_at = ?"], [new_status, json.dumps(history), now]
        for key, value in updates.items():
            if key not in allowed:
                raise LifecycleError(f"Field {key} cannot be updated.")
            sets.append(f"{key} = ?")
            args.append(json.dumps(value) if key == "reasons" else value)
        db.execute(f"UPDATE signals SET {', '.join(sets)} WHERE id = ?", (*args, signal_id))
    return get_signal(signal_id)


def risk_plan(strategy: str, direction: str, entry: float, profile: dict, symbol: str, reward_risk_target: float) -> Optional[dict]:
    """Entry/stop/target from the default template. None if not applicable."""
    params = CFD_ANALYSIS_PARAMETERS.get(symbol)
    buffer = params.regime_buffer_points if params else profile["row_size"]
    vah, val, poc = profile["vah"], profile["val"], profile["poc"]

    if strategy == "mean_reversion":
        if direction == "bearish":
            stop, target = vah + buffer, poc
            invalidation = f"Acceptance above VAH {vah} (+{buffer} buffer)."
        else:
            stop, target = val - buffer, poc
            invalidation = f"Acceptance below VAL {val} (-{buffer} buffer)."
    elif strategy == "trend_following":
        if direction == "bullish":
            stop = vah - buffer
            invalidation = f"Return inside value below VAH {vah} (-{buffer} buffer)."
        else:
            stop = val + buffer
            invalidation = f"Return inside value above VAL {val} (+{buffer} buffer)."
        risk = abs(entry - stop)
        target = entry + reward_risk_target * risk if direction == "bullish" else entry - reward_risk_target * risk
    elif strategy == "momentum_squeeze":
        stop = entry - buffer if direction == "bullish" else entry + buffer
        risk = abs(entry - stop)
        target = entry + reward_risk_target * risk if direction == "bullish" else entry - reward_risk_target * risk
        invalidation = f"Price moves {buffer} against the squeeze direction."
    else:
        return None

    if direction == "bullish" and not (stop < entry < target):
        return None
    if direction == "bearish" and not (target < entry < stop):
        return None
    return {"entry": entry, "stop_loss": stop, "take_profit": target, "invalidation": invalidation,
            "template_note": RISK_TEMPLATE_NOTE}
