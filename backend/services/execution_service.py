"""
MT5 execution engine: demo-only automated orders behind explicit gates.

Modes (TRADEPILOT_EXECUTION_MODE, read at startup):
- SIGNAL_ONLY (default): analysis and notifications only; never sends.
- DEMO_AUTO: sends market orders for published signals, but ONLY when
  every gate in ``pre_trade_checks`` passes, including a fresh positive
  demo verification of the connected account.
- LIVE_AUTO: refused in this build. Requesting it leaves the engine in
  SIGNAL_ONLY and reports why. There is no code path to real-money orders.

Every order carries a protective stop loss. Duplicate orders are prevented
by a unique ``client_ref`` per signal plus a check of open positions.
Position reconciliation, manual-close detection and restart recovery are
in ``reconcile``.
"""

import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional

from services import notification_service, risk_controls, signal_service, trading_store
from services.account_service import AccountService, account_service as default_accounts
from services.mt5_gateway import (
    DEAL_ENTRY_IN,
    DEAL_ENTRY_OUT,
    DEAL_ENTRY_OUT_BY,
    DEAL_REASON,
    DEAL_TYPE_BUY,
    ORDER_FILLING_FOK,
    ORDER_FILLING_IOC,
    ORDER_FILLING_RETURN,
    ORDER_TIME_GTC,
    ORDER_TYPE_BUY,
    ORDER_TYPE_SELL,
    SYMBOL_FILLING_FOK,
    SYMBOL_FILLING_IOC,
    SYMBOL_TRADE_MODE,
    TRADE_ACTION_DEAL,
    TRADE_ACTION_SLTP,
    TRADE_RETCODE_DONE,
    TRADE_RETCODE_DONE_PARTIAL,
    TRADE_RETCODE_PLACED,
    MT5Gateway,
    as_dict,
    gateway as default_gateway,
)


logger = logging.getLogger(__name__)

MODE_ENV_VAR = "TRADEPILOT_EXECUTION_MODE"
MODES = ("SIGNAL_ONLY", "DEMO_AUTO", "LIVE_AUTO")
MAGIC_NUMBER = 20261224
COMMENT_PREFIX = "TradePilot"
LIVE_AUTO_REFUSAL = (
    "LIVE_AUTO is disabled in this build: there is no code path to "
    "real-money execution. The engine stays in SIGNAL_ONLY."
)


def resolve_mode(raw: Optional[str]) -> dict:
    requested = (raw or "SIGNAL_ONLY").strip().upper()
    if requested not in MODES:
        return {"requested": requested, "effective": "SIGNAL_ONLY",
                "message": f"Unknown mode {requested!r}; using SIGNAL_ONLY."}
    if requested == "LIVE_AUTO":
        return {"requested": requested, "effective": "SIGNAL_ONLY", "message": LIVE_AUTO_REFUSAL}
    return {"requested": requested, "effective": requested, "message": None}


class ExecutionService:
    def __init__(self, gateway: MT5Gateway = default_gateway, accounts: AccountService = default_accounts,
                 mode: Optional[str] = None):
        self.gateway = gateway
        self.accounts = accounts
        self.mode = resolve_mode(mode if mode is not None else os.environ.get(MODE_ENV_VAR))
        self._lock = threading.Lock()
        self.last_reconcile: Optional[dict] = None

    # ---------------- status ----------------

    def status(self) -> dict:
        snapshot = self.accounts.last_snapshot or {}
        verification = snapshot.get("verification") or {}
        return {
            "mode": self.mode,
            "kill_switch": risk_controls.kill_switch_state(),
            "risk_settings": risk_controls.get_risk_settings(),
            "account_verified_demo": bool(verification.get("verified_demo")),
            "algo_trading_enabled": bool((snapshot.get("trading_permissions") or {}).get("terminal_algo_trading_enabled")),
            "magic_number": MAGIC_NUMBER,
            "live_auto": {"available": False, "message": LIVE_AUTO_REFUSAL},
            "last_reconcile": self.last_reconcile,
        }

    # ---------------- gates ----------------

    def pre_trade_checks(self, *, symbol: str, side: str, entry_hint: float, stop: float,
                         target: Optional[float], risk_percent: Optional[float] = None) -> dict:
        """
        All gates for one order. Returns an order plan or raises
        RiskRejection with the first failing reason. Never sends anything.
        """
        reject = risk_controls.RiskRejection
        settings = risk_controls.get_risk_settings()
        now = datetime.now(timezone.utc)

        if self.mode["effective"] != "DEMO_AUTO":
            raise reject(f"Execution mode is {self.mode['effective']}; orders are not sent.")
        if risk_controls.kill_switch_state()["active"]:
            raise reject("Emergency kill switch is active.")

        account = self.accounts.read()
        if account.get("status") != "connected":
            raise reject(f"MT5 account unavailable: {account.get('message')}")
        verification = account["verification"]
        if not verification["verified_demo"]:
            raise reject("Account is not positively verified as demo: " + "; ".join(verification["reasons"]))
        permissions = account["trading_permissions"]
        if not permissions["terminal_algo_trading_enabled"]:
            raise reject("Algo Trading is disabled in the MT5 terminal.")
        if permissions["terminal_trade_api_disabled"]:
            raise reject("The MT5 terminal has the trading API disabled.")
        if not permissions["account_trade_allowed"] or not permissions["account_expert_trading_allowed"]:
            raise reject("The account does not allow automated trading.")

        if not risk_controls.within_allowed_hours(settings, now):
            raise reject("Outside the configured trading hours.")

        spec = as_dict(self.gateway.call("symbol_info", symbol))
        if not spec:
            raise reject(f"MT5 symbol {symbol} not found.")
        mode_name = SYMBOL_TRADE_MODE.get(spec.get("trade_mode"), "unknown")
        if mode_name not in ("full", "long_only", "short_only"):
            raise reject(f"{symbol} is not tradable on this account (trade mode: {mode_name}).")
        if (side == "buy" and mode_name == "short_only") or (side == "sell" and mode_name == "long_only"):
            raise reject(f"{symbol} allows only {mode_name.replace('_', ' ')} trades.")

        tick = as_dict(self.gateway.call("symbol_info_tick", symbol))
        if not tick or not tick.get("bid") or not tick.get("ask"):
            raise reject(f"No current quote for {symbol}.")
        age = (now - self.gateway.server_msc_to_utc(tick["time_msc"])).total_seconds()
        if age > settings["max_quote_age_seconds"] or age < -5:
            raise reject(f"Quote for {symbol} is not fresh ({age:.1f} s).")

        bid, ask = float(tick["bid"]), float(tick["ask"])
        price = ask if side == "buy" else bid
        tick_size = spec.get("trade_tick_size") or spec.get("point")
        digits = spec.get("digits")
        point = spec.get("point") or tick_size
        stop = risk_controls.normalise_price(stop, tick_size, digits)
        target = risk_controls.normalise_price(target, tick_size, digits) if target else None

        if stop is None:
            raise reject("A protective stop loss is required.")
        if side == "buy" and not stop < price:
            raise reject("Stop loss must be below the entry price for a buy.")
        if side == "sell" and not stop > price:
            raise reject("Stop loss must be above the entry price for a sell.")
        if target is not None and ((side == "buy" and not target > price) or (side == "sell" and not target < price)):
            raise reject("Take profit is on the wrong side of the entry price.")
        min_distance = (spec.get("trade_stops_level") or 0) * point
        if abs(price - stop) < min_distance or (target is not None and abs(target - price) < min_distance):
            raise reject(f"Stop/target closer than the broker minimum distance ({min_distance}).")

        spread = ask - bid
        if spread > settings["max_spread_to_stop_ratio"] * abs(price - stop):
            raise reject(f"Spread {spread:.5g} exceeds {settings['max_spread_to_stop_ratio']:.0%} of the stop distance.")

        if target is not None:
            reward_risk = abs(target - price) / abs(price - stop)
            if reward_risk < settings["minimum_reward_risk"]:
                raise reject(f"Reward-to-risk {reward_risk:.2f} is below the minimum {settings['minimum_reward_risk']}.")
        else:
            reward_risk = None

        risk_percent = settings["risk_per_trade_percent"] if risk_percent is None else risk_percent
        if risk_percent > settings["max_risk_per_trade_percent"]:
            raise reject("Risk per trade exceeds the configured maximum.")
        equity = min(account["equity"], account["balance"])
        sizing = risk_controls.size_position(equity=equity, risk_percent=risk_percent, entry=price, stop=stop, spec=spec)

        self._check_exposure_limits(symbol, settings, account)

        order_type = ORDER_TYPE_BUY if side == "buy" else ORDER_TYPE_SELL
        margin = self.gateway.call("order_calc_margin", order_type, symbol, sizing["volume"], price)
        if margin is None:
            raise reject("Could not calculate the required margin.")
        if margin > account["margin_free"] * settings["margin_usage_limit"]:
            raise reject(f"Required margin {margin:.2f} exceeds the free-margin limit.")

        filling = spec.get("filling_mode") or 0
        type_filling = ORDER_FILLING_FOK if filling & SYMBOL_FILLING_FOK else (
            ORDER_FILLING_IOC if filling & SYMBOL_FILLING_IOC else ORDER_FILLING_RETURN)

        return {
            "symbol": symbol, "side": side, "order_type": order_type, "price": price, "stop_loss": stop,
            "take_profit": target, "volume": sizing["volume"], "sizing": sizing, "reward_risk": reward_risk,
            "risk_percent": risk_percent, "margin": margin, "type_filling": type_filling,
            "deviation": int(settings["max_slippage_points"]), "spread": spread, "quote_age_seconds": round(age, 2),
            "account": {"server": account["server"], "login_hash": self.accounts.locked_identity_hash()},
        }

    def _check_exposure_limits(self, symbol: str, settings: dict, account: dict) -> None:
        reject = risk_controls.RiskRejection
        positions = [as_dict(p) for p in (self.gateway.call("positions_get") or ())]
        ours = [p for p in positions if p.get("magic") == MAGIC_NUMBER]
        if len(ours) >= settings["max_open_positions"]:
            raise reject(f"Maximum open positions ({settings['max_open_positions']}) reached.")
        if sum(1 for p in ours if p.get("symbol") == symbol) >= settings["max_positions_per_symbol"]:
            raise reject(f"Maximum positions for {symbol} reached.")

        daily = self.daily_pnl(account)
        limit = account["balance"] * settings["max_daily_loss_percent"] / 100
        if daily["total"] <= -limit:
            self._limit_reached("daily_loss", f"Daily loss {daily['total']:.2f} reached the limit {-limit:.2f}.")
            raise reject("Maximum daily loss reached.")

        peak = max(trading_store.get_setting("equity_peak", 0.0) or 0.0, account["equity"], account["balance"])
        trading_store.set_setting("equity_peak", peak)
        drawdown = (peak - account["equity"]) / peak * 100 if peak else 0.0
        if drawdown >= settings["max_drawdown_percent"]:
            self._limit_reached("drawdown", f"Drawdown {drawdown:.2f}% reached the limit {settings['max_drawdown_percent']}%.")
            raise reject("Maximum account drawdown reached.")

    def _limit_reached(self, name: str, message: str) -> None:
        day = datetime.now(timezone.utc).date().isoformat()
        notification_service.publish("risk_limit_reached", "Risk limit reached", message, severity="critical",
                                     dedupe_key=f"risk_limit:{name}:{day}")

    def daily_pnl(self, account: dict) -> dict:
        """Closed P/L since 00:00 UTC (from MT5 deals) plus floating P/L."""
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        deals = [as_dict(d) for d in (self.gateway.call("history_deals_get", start - timedelta(days=1),
                                                       datetime.now(timezone.utc) + timedelta(days=1)) or ())]
        closed = 0.0
        for deal in deals:
            if deal.get("entry") in (DEAL_ENTRY_OUT, DEAL_ENTRY_OUT_BY) and deal.get("time_msc"):
                if self.gateway.server_msc_to_utc(deal["time_msc"]) >= start:
                    closed += float(deal.get("profit", 0)) + float(deal.get("commission", 0)) + float(deal.get("swap", 0)) + float(deal.get("fee", 0))
        floating = float(account.get("floating_profit") or 0.0)
        return {"closed": round(closed, 2), "floating": round(floating, 2), "total": round(closed + floating, 2),
                "since": start.isoformat()}

    # ---------------- execution ----------------

    def execute_signal(self, signal: dict) -> dict:
        """Signal must be EXECUTION_ELIGIBLE. Returns the order record."""
        with self._lock:
            client_ref = f"sig-{signal['id']}"
            with trading_store.connect() as db:
                existing = db.execute("SELECT * FROM orders WHERE client_ref = ?", (client_ref,)).fetchone()
            if existing:
                return dict(existing) | {"duplicate": True}

            side = "buy" if signal["direction"] == "bullish" else "sell"
            try:
                plan = self.pre_trade_checks(symbol=signal["symbol"], side=side, entry_hint=signal["entry"],
                                             stop=signal["stop_loss"], target=signal["take_profit"],
                                             risk_percent=signal.get("risk_percent"))
                comment = f"{COMMENT_PREFIX} {client_ref}"[:31]
                if self._open_position_with_comment(comment):
                    raise risk_controls.RiskRejection("A position for this signal is already open.")
            except risk_controls.RiskRejection as rejection:
                signal_service.transition(signal["id"], "REJECTED", str(rejection))
                notification_service.publish("order_rejected", f"Order blocked: {signal['symbol']}", str(rejection),
                                             severity="warning", dedupe_key=f"blocked:{client_ref}")
                return {"status": "BLOCKED", "client_ref": client_ref, "message": str(rejection)}

            return self._send(plan, client_ref, comment, signal_id=signal["id"])

    def _open_position_with_comment(self, comment: str) -> bool:
        positions = [as_dict(p) for p in (self.gateway.call("positions_get") or ())]
        return any(p.get("magic") == MAGIC_NUMBER and p.get("comment") == comment for p in positions)

    def _send(self, plan: dict, client_ref: str, comment: str, *, signal_id: Optional[int]) -> dict:
        request = {
            "action": TRADE_ACTION_DEAL, "symbol": plan["symbol"], "volume": plan["volume"],
            "type": plan["order_type"], "price": plan["price"], "sl": plan["stop_loss"],
            "deviation": plan["deviation"], "magic": MAGIC_NUMBER, "comment": comment,
            "type_time": ORDER_TIME_GTC, "type_filling": plan["type_filling"],
        }
        if plan["take_profit"] is not None:
            request["tp"] = plan["take_profit"]

        now = trading_store.utc_now()
        with trading_store.connect() as db:
            cursor = db.execute(
                "INSERT INTO orders(client_ref, signal_id, symbol, side, volume, requested_price, stop_loss, take_profit, "
                "status, account_server, account_login_hash, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'CHECKING', ?, ?, ?, ?)",
                (client_ref, signal_id, plan["symbol"], plan["side"], plan["volume"], plan["price"], plan["stop_loss"],
                 plan["take_profit"], plan["account"]["server"], plan["account"]["login_hash"], now, now),
            )
            order_id = cursor.lastrowid

        check = as_dict(self.gateway.call("order_check", request))
        if not check or check.get("retcode") not in (0, TRADE_RETCODE_DONE):
            message = f"order_check failed: retcode {check.get('retcode') if check else None} {check.get('comment') if check else self.gateway.last_error}"
            return self._finish(order_id, "REJECTED", message, signal_id, retcode=check.get("retcode") if check else None)

        self._update(order_id, status="SUBMITTED")
        notification_service.publish("order_submitted", f"Demo order submitted: {plan['side'].upper()} {plan['volume']} {plan['symbol']}",
                                     f"Entry ~{plan['price']} SL {plan['stop_loss']} TP {plan['take_profit']}",
                                     dedupe_key=f"submitted:{client_ref}")
        result = as_dict(self.gateway.send_order(request, authorised_by="execution_service"))
        retcode = result.get("retcode") if result else None

        if retcode in (TRADE_RETCODE_DONE, TRADE_RETCODE_DONE_PARTIAL, TRADE_RETCODE_PLACED):
            status = "PARTIALLY_FILLED" if retcode == TRADE_RETCODE_DONE_PARTIAL else "FILLED"
            self._update(order_id, status=status, retcode=retcode, message=result.get("comment"),
                         order_ticket=result.get("order"), deal_ticket=result.get("deal"),
                         position_ticket=result.get("order"), fill_price=result.get("price"),
                         filled_volume=result.get("volume"))
            if signal_id:
                signal_service.transition(signal_id, "EXECUTED", f"MT5 order {result.get('order')} {status.lower()}")
                signal_service.transition(signal_id, "MONITORED", "Position monitored by reconciliation.")
            notification_service.publish("order_filled", f"Demo order {status.lower().replace('_', ' ')}: {plan['symbol']}",
                                         f"Ticket {result.get('order')} at {result.get('price')} volume {result.get('volume')}",
                                         severity="success", dedupe_key=f"filled:{client_ref}")
            return self._order(order_id)

        message = f"order_send failed: retcode {retcode} {result.get('comment') if result else self.gateway.last_error}"
        return self._finish(order_id, "REJECTED", message, signal_id, retcode=retcode)

    def _finish(self, order_id, status, message, signal_id, retcode=None) -> dict:
        self._update(order_id, status=status, message=message, retcode=retcode)
        if signal_id:
            try:
                signal_service.transition(signal_id, "REJECTED", message)
            except signal_service.LifecycleError:
                pass
        notification_service.publish("order_rejected", "Demo order rejected", message, severity="warning",
                                     dedupe_key=f"rejected:{order_id}")
        return self._order(order_id)

    def _update(self, order_id: int, **fields) -> None:
        fields["updated_at"] = trading_store.utc_now()
        sets = ", ".join(f"{k} = ?" for k in fields)
        with trading_store.connect() as db:
            db.execute(f"UPDATE orders SET {sets} WHERE id = ?", (*fields.values(), order_id))

    def _order(self, order_id: int) -> dict:
        with trading_store.connect() as db:
            return dict(db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())

    def list_orders(self, limit: int = 200) -> list:
        with trading_store.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]

    # ---------------- reconciliation / position management ----------------

    def reconcile(self) -> dict:
        """
        Match stored open orders with MT5 positions. Detect closures (SL,
        TP, manual, stop-out) from deal history, restore missing protective
        stops on our positions (DEMO_AUTO only), and report everything.
        Runs at startup (restart recovery) and periodically.
        """
        if not self.gateway.ensure_connected():
            return {"status": "disconnected"}
        positions = {as_dict(p)["ticket"]: as_dict(p) for p in (self.gateway.call("positions_get") or ())}
        with trading_store.connect() as db:
            open_orders = [dict(r) for r in db.execute(
                "SELECT * FROM orders WHERE status IN ('FILLED', 'PARTIALLY_FILLED') AND closed_at IS NULL").fetchall()]

        closed, unprotected = [], []
        for order in open_orders:
            ticket = order["position_ticket"]
            position = positions.get(ticket)
            if position is None:
                closed.append(self._record_closure(order))
                continue
            if not position.get("sl"):
                unprotected.append(ticket)
                self._restore_stop(order, position)

        for ticket, position in positions.items():
            if position.get("magic") == MAGIC_NUMBER and not position.get("sl") and ticket not in unprotected:
                unprotected.append(ticket)
                notification_service.publish("protective_stop_missing", f"Position {ticket} has no stop loss",
                                             f"{position.get('symbol')} position opened by TradePilot has no stop loss.",
                                             severity="critical", dedupe_key=f"nostop:{ticket}")

        self.last_reconcile = {
            "at": trading_store.utc_now(), "open_positions": len(positions),
            "tradepilot_positions": sum(1 for p in positions.values() if p.get("magic") == MAGIC_NUMBER),
            "tracked_open_orders": len(open_orders) - len(closed), "closed_detected": len(closed),
            "unprotected": unprotected,
        }
        return self.last_reconcile

    def _record_closure(self, order: dict) -> dict:
        deals = [as_dict(d) for d in (self.gateway.call("history_deals_get", position=order["position_ticket"]) or ())]
        exits = [d for d in deals if d.get("entry") in (DEAL_ENTRY_OUT, DEAL_ENTRY_OUT_BY)]
        if not exits:
            # Position missing but no closing deal yet (history not synced): try again next cycle.
            return {"order_id": order["id"], "status": "pending_history"}
        last = exits[-1]
        reason = DEAL_REASON.get(last.get("reason"), "unknown")
        profit = sum(float(d.get("profit", 0)) + float(d.get("commission", 0)) + float(d.get("swap", 0)) + float(d.get("fee", 0)) for d in deals)
        closed_at = self.gateway.server_msc_to_utc(last["time_msc"]).isoformat() if last.get("time_msc") else trading_store.utc_now()
        self._update(order["id"], status="CLOSED", close_reason=reason, close_price=last.get("price"),
                     profit=round(profit, 2), closed_at=closed_at)
        if order.get("signal_id"):
            for status, note in (("CLOSED", f"Closed by {reason}"), ("ANALYSED", f"Result {profit:.2f}")):
                try:
                    signal_service.transition(order["signal_id"], status, note)
                except signal_service.LifecycleError:
                    pass
        kind = {"stop_loss": "stop_loss_hit", "take_profit": "take_profit_hit"}.get(
            reason, "manual_close_detected" if reason in ("client", "mobile", "web") else "position_closed")
        notification_service.publish(kind, f"{order['symbol']} position closed ({reason.replace('_', ' ')})",
                                     f"Ticket {order['position_ticket']} closed at {last.get('price')}; result {profit:.2f}.",
                                     severity="success" if profit >= 0 else "warning",
                                     dedupe_key=f"closed:{order['position_ticket']}")
        return {"order_id": order["id"], "status": "closed", "reason": reason, "profit": round(profit, 2)}

    def _restore_stop(self, order: dict, position: dict) -> None:
        message = f"{order['symbol']} ticket {position['ticket']} has no stop loss."
        if self.mode["effective"] == "DEMO_AUTO" and order.get("stop_loss") and not risk_controls.kill_switch_state()["active"]:
            request = {"action": TRADE_ACTION_SLTP, "symbol": order["symbol"], "position": position["ticket"],
                       "sl": order["stop_loss"], "tp": order.get("take_profit") or 0.0, "magic": MAGIC_NUMBER}
            result = as_dict(self.gateway.send_order(request, authorised_by="execution_service"))
            if result and result.get("retcode") == TRADE_RETCODE_DONE:
                message += f" Restored stop loss {order['stop_loss']}."
            else:
                message += f" Restoring the stop failed (retcode {result.get('retcode') if result else None})."
        notification_service.publish("protective_stop_missing", f"Stop loss missing: {order['symbol']}", message,
                                     severity="critical", dedupe_key=f"nostop:{position['ticket']}:{order.get('stop_loss')}")

    # ---------------- kill switch ----------------

    def activate_kill_switch(self, reason: str) -> dict:
        state = risk_controls.set_kill_switch(True, reason)
        notification_service.publish("kill_switch", "Emergency kill switch activated",
                                     f"{reason} No new orders will be sent. Existing positions keep their stops.",
                                     severity="critical", dedupe_key=f"kill:{state['changed_at']}")
        notification_service.publish("execution_stopped", "Execution engine stopped", reason, severity="critical",
                                     dedupe_key=f"stopped:{state['changed_at']}")
        return state

    def deactivate_kill_switch(self, reason: str) -> dict:
        state = risk_controls.set_kill_switch(False, reason)
        notification_service.publish("kill_switch", "Kill switch released", reason, severity="warning",
                                     dedupe_key=f"release:{state['changed_at']}")
        return state


execution_service = ExecutionService()
