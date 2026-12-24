"""
Signal pipeline: AMT analysis -> lifecycle -> risk -> publish -> (demo) execution.

Only a StrategyEngine result with status ``eligible`` (all of the original
model's confirmations met) is confirmed and can be published. Setups
whose confirmations are unmet or unavailable are stored as DETECTED and
never published or traded.
"""

import logging
from typing import Optional

from services import notification_service, risk_controls, signal_service, trading_store
from services.amt_service import AMTService, amt_service as default_amt
from services.execution_service import ExecutionService, execution_service as default_execution
from services.risk_manager import RiskManager


logger = logging.getLogger(__name__)

STRATEGIES = ("mean_reversion", "trend_following", "momentum_squeeze")


def strategy_switches() -> dict:
    stored = trading_store.get_setting("strategy_enabled", {}) or {}
    return {name: bool(stored.get(name, True)) for name in STRATEGIES}


def set_strategy_enabled(name: str, enabled: bool) -> dict:
    if name not in STRATEGIES:
        raise ValueError(f"Unknown strategy {name}.")
    switches = strategy_switches()
    switches[name] = bool(enabled)
    trading_store.set_setting("strategy_enabled", switches)
    return switches


class TradingPipeline:
    def __init__(self, amt: AMTService = default_amt, execution: ExecutionService = default_execution):
        self.amt = amt
        self.execution = execution

    def process_symbol(self, symbol: str, analysis: Optional[dict] = None) -> dict:
        analysis = analysis or self.amt.analyse(symbol)
        outcome = {"symbol": symbol, "detected": [], "published": [], "rejected": []}
        strategies = analysis.get("strategies") or {}
        profile = analysis.get("previous_profile") or analysis.get("current_profile")
        if not strategies or not profile:
            return outcome

        switches = strategy_switches()
        settings = risk_controls.get_risk_settings()
        session_date = analysis["session"]["date"]
        entry = analysis.get("last_close")

        for name, result in strategies.items():
            direction = result.get("direction")
            if not switches.get(name) or direction not in ("bullish", "bearish") or entry is None:
                continue

            plan = signal_service.risk_plan(name, direction, entry, profile, symbol, settings["reward_risk_target"])
            level = profile["vah"] if direction == "bearish" else profile["val"]
            fields = {
                "dedupe_key": signal_service.dedupe_key(name, symbol, direction, session_date, level),
                "strategy": name, "symbol": symbol, "direction": direction,
                "regime": (analysis.get("regime") or {}).get("regime"),
                "entry": entry, "stop_loss": plan["stop_loss"] if plan else None,
                "take_profit": plan["take_profit"] if plan else None,
                "data_source": "MT5 broker OHLC (M30) + value area; order flow: "
                               + ("genuine trades" if analysis["order_flow"]["genuine_trade_data"] else "unavailable"),
                "confirmations": {"engine_status": result["status"], "order_flow_inputs": result.get("order_flow_inputs", "provided")},
                "invalidation": plan["invalidation"] if plan else None,
                "reasons": result.get("reasons", []),
            }
            signal, created = signal_service.record_detection(fields)
            if created:
                outcome["detected"].append(signal["id"])
            if result["status"] != "eligible" or signal["status"] != "DETECTED":
                continue

            self._confirm_and_publish(signal, result, plan, settings, outcome)
        return outcome

    def _confirm_and_publish(self, signal, result, plan, settings, outcome) -> None:
        signal_id = signal["id"]
        signal_service.transition(signal_id, "CONFIRMED", "; ".join(result.get("reasons", [])))
        if plan is None:
            signal_service.transition(signal_id, "REJECTED", "No valid entry/stop/target for this setup.")
            outcome["rejected"].append(signal_id)
            return

        # The existing RiskManager uses "long"/"short".
        side = "long" if signal["direction"] == "bullish" else "short"
        validation = RiskManager(max_risk_percent=settings["max_risk_per_trade_percent"],
                                 minimum_reward_risk=settings["minimum_reward_risk"]).validate_trade(
            side=side, entry_price=plan["entry"], stop_loss=plan["stop_loss"], take_profit=plan["take_profit"],
            risk_percent=settings["risk_per_trade_percent"])
        if not validation["valid"]:
            signal_service.transition(signal_id, "REJECTED", validation["reason"])
            notification_service.publish("risk_rejected", f"Signal rejected by risk: {signal['symbol']}", validation["reason"],
                                         severity="warning", dedupe_key=f"riskreject:{signal_id}")
            outcome["rejected"].append(signal_id)
            return

        reward_risk = validation["reward_risk"]["reward_risk_ratio"] if isinstance(validation.get("reward_risk"), dict) else None
        signal_service.transition(signal_id, "RISK_VALIDATED", "Risk template validated.",
                                  risk_percent=settings["risk_per_trade_percent"], reward_risk=reward_risk)
        signal = signal_service.transition(signal_id, "PUBLISHED", "Published to dashboard.")
        notification_service.publish(
            "signal_confirmed", f"AMT signal: {signal['direction']} {signal['symbol']} ({signal['strategy'].replace('_', ' ')})",
            f"Entry ~{plan['entry']} SL {plan['stop_loss']} TP {plan['take_profit']}. Confirmation score is not a probability of profit.",
            severity="success", dedupe_key=f"published:{signal_id}", data={"signal_id": signal_id})
        outcome["published"].append(signal_id)

        if self.execution.mode["effective"] == "DEMO_AUTO":
            signal_service.transition(signal_id, "EXECUTION_ELIGIBLE", "DEMO_AUTO mode.")
            self.execution.execute_signal(signal_service.get_signal(signal_id))


trading_pipeline = TradingPipeline()
