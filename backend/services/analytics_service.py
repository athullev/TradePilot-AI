"""
Performance analytics from genuine MT5 deal history only.

Closed trades are rebuilt from ``history_deals_get`` grouped by position.
No sample or simulated trades are ever included. R-multiples are given
only for TradePilot orders whose stop loss is recorded; manual trades
have no known initial risk, so their R is ``None``.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from services import trading_store
from services.mt5_gateway import (
    DEAL_ENTRY_IN,
    DEAL_ENTRY_OUT,
    DEAL_ENTRY_OUT_BY,
    DEAL_REASON,
    DEAL_TYPE_BUY,
    DEAL_TYPE_SELL,
    MT5Gateway,
    as_dict,
    gateway as default_gateway,
)


def _net(deal: dict) -> float:
    return sum(float(deal.get(k, 0) or 0) for k in ("profit", "commission", "swap", "fee"))


class AnalyticsService:
    def __init__(self, gateway: MT5Gateway = default_gateway):
        self.gateway = gateway

    def closed_trades(self, days: int = 365) -> Optional[list]:
        if not self.gateway.ensure_connected():
            return None
        start = datetime.now(timezone.utc) - timedelta(days=days)
        deals = [as_dict(d) for d in (self.gateway.call("history_deals_get", start, datetime.now(timezone.utc) + timedelta(days=1)) or ())]
        by_position = defaultdict(list)
        for deal in deals:
            if deal.get("type") in (DEAL_TYPE_BUY, DEAL_TYPE_SELL) and deal.get("position_id"):
                by_position[deal["position_id"]].append(deal)

        with trading_store.connect() as db:
            orders = {r["position_ticket"]: dict(r) for r in db.execute(
                "SELECT o.*, s.strategy FROM orders o LEFT JOIN signals s ON s.id = o.signal_id "
                "WHERE o.position_ticket IS NOT NULL").fetchall()}

        trades = []
        for position_id, group in by_position.items():
            group.sort(key=lambda d: d.get("time_msc", 0))
            entries = [d for d in group if d.get("entry") == DEAL_ENTRY_IN]
            exits = [d for d in group if d.get("entry") in (DEAL_ENTRY_OUT, DEAL_ENTRY_OUT_BY)]
            if not entries or not exits:
                continue
            first, last = entries[0], exits[-1]
            profit = round(sum(_net(d) for d in group), 2)
            order = orders.get(position_id)
            r_multiple = None
            if order and order.get("stop_loss") and order.get("fill_price"):
                spec = as_dict(self.gateway.call("symbol_info", first["symbol"]))
                tick_size, tick_value = spec.get("trade_tick_size"), spec.get("trade_tick_value_loss") or spec.get("trade_tick_value")
                if tick_size and tick_value:
                    risk = abs(order["fill_price"] - order["stop_loss"]) / tick_size * tick_value * float(first["volume"])
                    r_multiple = round(profit / risk, 2) if risk else None
            trades.append({
                "position_id": position_id,
                "symbol": first["symbol"],
                "direction": "buy" if first["type"] == DEAL_TYPE_BUY else "sell",
                "volume": float(first["volume"]),
                "entry_price": float(first["price"]),
                "exit_price": float(last["price"]),
                "opened_at": self.gateway.server_msc_to_utc(first["time_msc"]).isoformat(),
                "closed_at": self.gateway.server_msc_to_utc(last["time_msc"]).isoformat(),
                "profit": profit,
                "close_reason": DEAL_REASON.get(last.get("reason"), "unknown"),
                "source": "tradepilot" if order else "manual_or_other",
                "strategy": order.get("strategy") if order else None,
                "r_multiple": r_multiple,
            })
        trades.sort(key=lambda t: t["closed_at"])
        return trades

    def summary(self, days: int = 365) -> dict:
        trades = self.closed_trades(days)
        if trades is None:
            return {"status": "disconnected", "message": "MT5 is not connected."}
        base = {"status": "success", "source": "MT5 history_deals_get (genuine account deals)",
                "period_days": days, "trade_count": len(trades), "trades": trades[-200:]}
        if not trades:
            return base | {"message": "No closed trades on this account in the period.", "metrics": None,
                           "daily": [], "monthly": [], "by_strategy": []}

        wins = [t["profit"] for t in trades if t["profit"] > 0]
        losses = [t["profit"] for t in trades if t["profit"] < 0]
        gross_win, gross_loss = sum(wins), -sum(losses)
        r_values = [t["r_multiple"] for t in trades if t["r_multiple"] is not None]

        equity, peak, max_dd = 0.0, 0.0, 0.0
        for t in trades:
            equity += t["profit"]
            peak = max(peak, equity)
            max_dd = max(max_dd, peak - equity)

        def bucket(key_len):
            totals = defaultdict(lambda: {"profit": 0.0, "trades": 0, "wins": 0})
            for t in trades:
                key = t["closed_at"][:key_len]
                totals[key]["profit"] += t["profit"]; totals[key]["trades"] += 1; totals[key]["wins"] += t["profit"] > 0
            return [{"period": k, "profit": round(v["profit"], 2), "trades": v["trades"], "wins": v["wins"]}
                    for k, v in sorted(totals.items())]

        strategies = defaultdict(list)
        for t in trades:
            strategies[t["strategy"] or t["source"]].append(t["profit"])

        metrics = {
            "net_profit": round(sum(t["profit"] for t in trades), 2),
            "win_rate_percent": round(len(wins) / len(trades) * 100, 2),
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss else None,
            "average_win": round(gross_win / len(wins), 2) if wins else None,
            "average_loss": round(-gross_loss / len(losses), 2) if losses else None,
            "average_r_multiple": round(sum(r_values) / len(r_values), 2) if r_values else None,
            "r_multiple_trades": len(r_values),
            "max_drawdown_closed_trades": round(max_dd, 2),
        }
        return base | {
            "metrics": metrics,
            "daily": bucket(10),
            "monthly": bucket(7),
            "by_strategy": [{"strategy": k, "trades": len(v), "net_profit": round(sum(v), 2),
                             "win_rate_percent": round(sum(p > 0 for p in v) / len(v) * 100, 2)} for k, v in strategies.items()],
        }


analytics_service = AnalyticsService()
