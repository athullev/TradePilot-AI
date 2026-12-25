from math import isfinite
from hashlib import sha256
import json

from services.strategy_engine import StrategyEngine
from services.value_area import value_area_proximity
from services.risk_manager import RiskManager
from services.strategy_signal_scorer import StrategySignalScorer
from services.market_data_store import save_strategy_alert


class StrategyIntegration:
    """
    Connects OrderFlowAnalyzer output to StrategyEngine.

    Mean reversion uses the current volume profile.
    Trend following uses the previous completed session's
    frozen value area and confirmed breakout acceptance.

    Risk integration:
    - Validates trade risk.
    - Calculates position size when account and instrument
      specifications are supplied.
    - Does not execute trades.

    Signal scoring:
    - Scores available strategy confirmations.
    - Checks directional alignment.
    - Requires risk approval for setup eligibility.

    Alert integration:
    - Saves alerts only for eligible strategies.
    - Requires explicit risk approval.
    - Prevents duplicate alerts.
    """

    def __init__(
        self,
        strategy_engine=None,
        risk_manager=None,
        signal_scorer=None,
    ):
        self.strategy_engine = strategy_engine or StrategyEngine()
        self.risk_manager = risk_manager or RiskManager()
        self.signal_scorer = signal_scorer or StrategySignalScorer()

    @staticmethod
    def _number(value):
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
        )

    @staticmethod
    def _direction(value):
        if not isinstance(value, dict):
            return None

        direction = value.get("direction")

        if direction in ("bullish", "bearish"):
            return direction

        signal_type = value.get("type")

        if signal_type in ("bullish", "bullish_divergence"):
            return "bullish"

        if signal_type in ("bearish", "bearish_divergence"):
            return "bearish"

        return None

    @staticmethod
    def _valid_value_area(vah, val):
        return (
            StrategyIntegration._number(vah)
            and StrategyIntegration._number(val)
            and val > 0
            and vah > val
        )

    def _evaluate_risk(self, analysis):
        """
        Validate trade risk and calculate position size.
        """

        risk_parameters = analysis.get("risk_parameters")

        if risk_parameters is None:
            return {
                "status": "not_configured",
                "approved": False,
                "position_sizing": {
                    "status": "not_configured",
                },
                "message": "Risk parameters have not been supplied.",
            }

        if not isinstance(risk_parameters, dict):
            return {
                "status": "rejected",
                "approved": False,
                "position_sizing": {
                    "status": "not_configured",
                },
                "message": "Risk parameters must be a dictionary.",
            }

        required_fields = (
            "side",
            "entry_price",
            "stop_loss",
            "take_profit",
        )

        missing_fields = [
            field
            for field in required_fields
            if field not in risk_parameters
        ]

        if missing_fields:
            return {
                "status": "not_configured",
                "approved": False,
                "missing_fields": missing_fields,
                "position_sizing": {
                    "status": "not_configured",
                },
                "message": "Required trade risk parameters are missing.",
            }

        try:
            risk_result = self.risk_manager.validate_trade(
                side=risk_parameters["side"],
                entry_price=risk_parameters["entry_price"],
                stop_loss=risk_parameters["stop_loss"],
                take_profit=risk_parameters["take_profit"],
                risk_percent=risk_parameters.get("risk_percent", 0.5),
            )

            if not isinstance(risk_result, dict):
                return {
                    "status": "rejected",
                    "approved": False,
                    "position_sizing": {
                        "status": "not_calculated",
                    },
                    "message": "Risk manager returned an invalid result.",
                }

            if risk_result.get("valid") is not True:
                return {
                    **risk_result,
                    "approved": False,
                    "position_sizing": {
                        "status": "not_calculated",
                    },
                }

            sizing_fields = (
                "account_balance",
                "point_value",
            )

            missing_sizing_fields = [
                field
                for field in sizing_fields
                if field not in risk_parameters
            ]

            if missing_sizing_fields:
                return {
                    **risk_result,
                    "approved": True,
                    "position_sizing": {
                        "status": "not_configured",
                        "missing_fields": missing_sizing_fields,
                        "message": (
                            "Trade risk is valid, but position sizing "
                            "requires account balance and point value."
                        ),
                    },
                }

            position_size = self.risk_manager.calculate_position_size(
                account_balance=risk_parameters["account_balance"],
                entry_price=risk_parameters["entry_price"],
                stop_loss=risk_parameters["stop_loss"],
                point_value=risk_parameters["point_value"],
                risk_percent=risk_parameters.get("risk_percent", 0.5),
                quantity_step=risk_parameters.get("quantity_step", 1.0),
                min_quantity=risk_parameters.get("min_quantity", 0.0),
                max_quantity=risk_parameters.get("max_quantity"),
            )

            if not isinstance(position_size, dict):
                position_size = {
                    "status": "error",
                    "message": "Position sizing returned an invalid result.",
                }

            return {
                **risk_result,
                "approved": True,
                "position_sizing": position_size,
            }

        except (ValueError, TypeError) as error:
            return {
                "status": "rejected",
                "approved": False,
                "position_sizing": {
                    "status": "rejected",
                },
                "message": str(error),
            }

    @staticmethod
    def _enum_value(value):
        return value.value if hasattr(value, "value") else value

    @staticmethod
    def _risk_side_for_direction(direction):
        if direction == "bullish":
            return "long"
        if direction == "bearish":
            return "short"
        return None

    @staticmethod
    def _stable_event_identity(analysis):
        """
        Return a stable identifier for one source event/evaluation.

        Price is deliberately excluded: separate events can occur at
        the same price and must not be deduplicated as one event.
        """
        for key in ("source_event_id", "event_id"):
            value = analysis.get(key)
            if isinstance(value, (str, int)) and not isinstance(value, bool):
                if str(value).strip():
                    return f"{key}:{value}"

        for key in ("timestamp", "event_timestamp"):
            value = analysis.get(key)
            if value is not None and not isinstance(value, (dict, list, bool)):
                text_value = str(value).strip()
                if text_value:
                    return f"{key}:{text_value}"

        # processed_trade_count is deliberately NOT used: it restarts
        # after an analyzer reset or backend restart, so it would collide
        # with earlier alerts and silently suppress new ones.
        return None

    @staticmethod
    def _bar_episode(analysis):
        """
        Return the setup episode for bar-based deduplication: the start
        of the analysis's current market bar plus its session date, or
        None when the analysis has no bar.
        """
        market_bar = analysis.get("market_bar")

        if not isinstance(market_bar, dict):
            return None

        bar = market_bar.get("current_bar")

        if not isinstance(bar, dict):
            return None

        bar_start = bar.get("timestamp")

        if hasattr(bar_start, "isoformat"):
            bar_start = bar_start.isoformat()

        if not isinstance(bar_start, str) or not bar_start.strip():
            return None

        session = analysis.get("session_reference")
        session_date = (
            session.get("current_session_date")
            if isinstance(session, dict)
            else None
        )

        return f"session:{session_date}|bar:{bar_start.strip()}"

    def _alert_identity(self, analysis):
        """
        One alert per symbol, market type, strategy, direction and setup
        episode. The episode is the current 1-minute bar (with its session
        date) when available, otherwise the stable source event identity.
        """
        episode = self._bar_episode(analysis)

        if episode is not None:
            return "bar", episode

        event_identity = self._stable_event_identity(analysis)

        if event_identity is not None:
            return "event", event_identity

        return None, None

    def _create_eligible_alerts(
        self,
        analysis,
        strategies,
        risk_validation,
        signal_score,
        persist=True,
    ):
        """
        Persist alerts only when strategy eligibility,
        signal scoring and risk approval are all confirmed.

        With persist=False nothing is written; each alert that would be
        created is returned with status "preview".
        """

        if not isinstance(signal_score, dict):
            return []

        if signal_score.get("eligible") is not True:
            return []

        if risk_validation.get("approved") is not True:
            return []

        signal_direction = signal_score.get("direction")

        if signal_direction not in ("bullish", "bearish"):
            return []

        expected_risk_side = self._risk_side_for_direction(signal_direction)
        approved_risk_side = risk_validation.get("side")

        if (
            not isinstance(approved_risk_side, str)
            or approved_risk_side.strip().lower() != expected_risk_side
        ):
            return [{
                "status": "skipped",
                "reason": "Risk-approved side does not match signal direction.",
            }]

        symbol = self._enum_value(analysis.get("symbol"))
        market_type = self._enum_value(analysis.get("market_type"))

        if not isinstance(symbol, str) or not symbol:
            return []

        if not isinstance(market_type, str) or not market_type:
            return []

        score = signal_score.get("score")

        if not isinstance(score, int) or isinstance(score, bool):
            return []

        setup_quality = signal_score.get("setup_quality", "unknown")

        if not isinstance(setup_quality, str):
            setup_quality = "unknown"

        # Never use price as an event identifier: distinct events can
        # occur at the same price. Skip persistence when no stable identity
        # is available rather than risking permanent false deduplication.
        identity_basis, event_identity = self._alert_identity(analysis)

        if event_identity is None:
            return [{
                "status": "skipped",
                "reason": (
                    "No stable event identity was supplied; "
                    "alert persistence was skipped."
                ),
            }]

        created_alerts = []

        for strategy_name, strategy_result in strategies.items():
            if not isinstance(strategy_result, dict):
                continue

            if strategy_result.get("eligible") is not True:
                continue

            direction = strategy_result.get("direction")

            if direction != signal_direction:
                continue

            dedupe_source = "|".join(
                [
                    str(symbol),
                    str(market_type),
                    str(strategy_name),
                    str(direction),
                    str(event_identity),
                ]
            )

            dedupe_key = sha256(
                dedupe_source.encode("utf-8")
            ).hexdigest()

            message = (
                strategy_result.get("message")
                or signal_score.get("message")
                or f"Eligible {strategy_name} setup detected."
            )

            payload = {
                "source": "automatic_strategy_evaluation",
                "current_price": analysis.get("current_price"),
                "strategy_result": strategy_result,
                "signal_score": signal_score,
                "risk_validation": risk_validation,
                "confirmations": signal_score.get("confirmations", {}),
                "alert_identity": {
                    "basis": identity_basis,
                    "episode": event_identity,
                    "source_event_id": analysis.get("source_event_id"),
                },
            }

            # Ensure the payload can be stored as JSON.
            safe_payload = json.loads(
                json.dumps(payload, default=str)
            )

            if not persist:
                created_alerts.append({
                    "strategy": strategy_name,
                    "status": "preview",
                    "alert_id": None,
                    "duplicate": None,
                    "message": "Dry run: this alert was not saved.",
                })
                continue

            try:
                alert_result = save_strategy_alert(
                    symbol=symbol,
                    market_type=market_type,
                    strategy=strategy_name,
                    direction=direction,
                    score=score,
                    setup_quality=setup_quality,
                    message=message,
                    payload=safe_payload,
                    dedupe_key=dedupe_key,
                )

                created_alerts.append({
                    "strategy": strategy_name,
                    **alert_result,
                })

            except Exception as error:
                created_alerts.append({
                    "strategy": strategy_name,
                    "status": "error",
                    "message": str(error),
                })

        return created_alerts

    def evaluate(self, analysis: dict, persist_alerts: bool = True) -> dict:
        """
        Evaluate strategies for one analysis.

        persist_alerts=False performs a dry run: eligible alerts are
        reported with status "preview" but never written. Use this for
        caller-supplied analyses that did not come from the live
        order-flow pipeline.
        """
        if not isinstance(analysis, dict):
            raise ValueError("Analysis must be a dictionary.")

        if not isinstance(persist_alerts, bool):
            raise ValueError("persist_alerts must be a boolean.")

        profile = analysis.get("volume_profile") or {}
        cvd = analysis.get("cvd") or {}
        footprint = analysis.get("footprint") or {}
        absorption = analysis.get("absorption") or {}
        tape_speed = analysis.get("tape_speed") or {}
        big_order = analysis.get("big_order") or {}

        sections = {
            "volume_profile": profile,
            "cvd": cvd,
            "footprint": footprint,
            "absorption": absorption,
            "tape_speed": tape_speed,
            "big_order": big_order,
        }

        for name, section in sections.items():
            if not isinstance(section, dict):
                sections[name] = {}

        current_price = analysis.get("current_price")
        vah = profile.get("vah")
        val = profile.get("val")

        if (
            not self._number(current_price)
            or current_price <= 0
            or not self._valid_value_area(vah, val)
        ):
            return {
                "status": "insufficient_data",
                "message": (
                    "Current price or lifetime value area levels "
                    "unavailable or invalid."
                ),
                "strategies": {},
                "risk_validation": {
                    "status": "not_evaluated",
                    "approved": False,
                    "message": (
                        "Strategy evaluation requires valid market data."
                    ),
                },
                "signal_score": self.signal_scorer.evaluate({
                    "status": "insufficient_data",
                }),
                "alerts": [],
                "alerts_persisted": persist_alerts,
            }

        # 1. CVD direction
        cumulative_delta = cvd.get("cumulative_delta")
        cvd_direction = "unknown"

        if (
            self._number(cumulative_delta)
            and self._number(cvd.get("processed_trades"))
            and cvd["processed_trades"] > 0
        ):
            if cumulative_delta > 0:
                cvd_direction = "bullish"
            elif cumulative_delta < 0:
                cvd_direction = "bearish"

        # 2. Footprint direction
        footprint_delta = footprint.get("total_delta")
        footprint_direction = "unknown"

        if (
            self._number(footprint_delta)
            and self._number(footprint.get("processed_trades"))
            and footprint.get("processed_trades") > 0
        ):
            if footprint_delta > 0:
                footprint_direction = "bullish"
            elif footprint_delta < 0:
                footprint_direction = "bearish"

        # 3. Absorption confirmation
        signals = absorption.get("signals", [])

        if not isinstance(signals, list):
            signals = []

        absorption_types = {
            signal.get("type")
            for signal in signals
            if isinstance(signal, dict)
        }

        buying_absorption = (
            "buying_absorption" in absorption_types
        )

        selling_absorption = (
            "selling_absorption" in absorption_types
        )

        # 4. Newly completed-bar CVD divergence
        bar_result = analysis.get("bar_divergence_result")

        if not isinstance(bar_result, dict):
            bar_result = {}

        divergence = bar_result.get("divergence")
        divergence_direction = self._direction(divergence)

        cvd_divergence_confirmed = (
            divergence_direction is not None
        )

        # 5. Mean-reversion proximity
        proximity = value_area_proximity(current_price, vah, val)
        near_vah = proximity.near_vah
        near_val = proximity.near_val

        # 6. Direction-specific mean-reversion confirmation
        bearish_reversal_confirmed = (
            near_vah
            and divergence_direction == "bearish"
            and selling_absorption
        )

        bullish_reversal_confirmed = (
            near_val
            and divergence_direction == "bullish"
            and buying_absorption
        )

        mean_reversion_confirmed = (
            bearish_reversal_confirmed
            or bullish_reversal_confirmed
        )

        # 7. Large-order evidence. Directional alignment is checked
        # after the setup direction has been determined below.
        large_order_raw = (
            big_order.get("is_large_order") is True
            and big_order.get("aggressor_side") in ("buy", "sell")
        )
        large_order_direction = {
            "buy": "bullish",
            "sell": "bearish",
        }.get(big_order.get("aggressor_side"))

        # 8. Tape speed
        trades_per_second = tape_speed.get(
            "trades_per_second", 0.0
        )

        if not self._number(trades_per_second):
            trades_per_second = 0.0

        # 9. Previous completed session reference levels
        session_reference = analysis.get("session_reference")

        if not isinstance(session_reference, dict):
            session_reference = {}

        reference_levels = session_reference.get(
            "reference_levels"
        )

        if not isinstance(reference_levels, dict):
            reference_levels = {}

        session_vah = reference_levels.get("vah")
        session_val = reference_levels.get("val")

        session_levels_valid = self._valid_value_area(
            session_vah,
            session_val,
        )

        # 10. Breakout acceptance
        breakout_summary = analysis.get("breakout_acceptance")

        if not isinstance(breakout_summary, dict):
            breakout_summary = {}

        accepted_by_engine = (
            breakout_summary.get("breakout_accepted") is True
        )

        breakout_direction = breakout_summary.get("direction")

        if breakout_direction not in ("bullish", "bearish"):
            breakout_direction = None

        if session_levels_valid:
            if current_price > session_vah:
                price_breakout_direction = "bullish"
            elif current_price < session_val:
                price_breakout_direction = "bearish"
            else:
                price_breakout_direction = None
        else:
            price_breakout_direction = None

        breakout_accepted = (
            session_levels_valid
            and accepted_by_engine
            and breakout_direction is not None
            and breakout_direction == price_breakout_direction
        )

        # Match large-order aggressor direction to the same setup-direction
        # priority used by StrategySignalScorer.
        if breakout_accepted:
            setup_direction = breakout_direction
        elif cvd_divergence_confirmed:
            setup_direction = divergence_direction
        elif near_val:
            setup_direction = "bullish"
        elif near_vah:
            setup_direction = "bearish"
        else:
            setup_direction = None

        large_order_detected = (
            large_order_raw
            and setup_direction in ("bullish", "bearish")
            and large_order_direction == setup_direction
        )

        # 11. Evaluate mean reversion and momentum
        results = self.strategy_engine.evaluate_all(
            current_price=current_price,
            vah=vah,
            val=val,
            cvd_divergence=mean_reversion_confirmed,
            absorption_confirmed=mean_reversion_confirmed,
            cvd_direction=cvd_direction,
            footprint_direction=footprint_direction,
            breakout_accepted=False,
            trades_per_second=trades_per_second,
            large_order_detected=large_order_detected,
        )

        # 12. Evaluate trend following using frozen session levels
        trend_vah = session_vah if session_levels_valid else vah
        trend_val = session_val if session_levels_valid else val

        results["trend_following"] = (
            self.strategy_engine.evaluate_trend_following(
                current_price=current_price,
                vah=trend_vah,
                val=trend_val,
                cvd_direction=cvd_direction,
                footprint_direction=footprint_direction,
                breakout_accepted=breakout_accepted,
            )
        )

        # 13. Validate risk and calculate position size
        risk_validation = self._evaluate_risk(analysis)

        # 14. Build the strategy evaluation result
        evaluation_result = {
            "status": "evaluated",
            "symbol": self._enum_value(analysis.get("symbol")),
            "market_type": self._enum_value(analysis.get("market_type")),
            "current_price": current_price,

            "confirmations": {
                "cvd_direction": cvd_direction,
                "footprint_direction": footprint_direction,
                "cvd_divergence": cvd_divergence_confirmed,
                "divergence_direction": divergence_direction,
                "near_vah": near_vah,
                "near_val": near_val,
                "buying_absorption": buying_absorption,
                "selling_absorption": selling_absorption,
                "bullish_reversal_confirmed": (
                    bullish_reversal_confirmed
                ),
                "bearish_reversal_confirmed": (
                    bearish_reversal_confirmed
                ),
                "mean_reversion_confirmed": (
                    mean_reversion_confirmed
                ),
                "large_order_detected": large_order_detected,
                "large_order_direction": large_order_direction,
                "session_reference_available": (
                    session_levels_valid
                ),
                "session_reference_vah": (
                    session_vah if session_levels_valid else None
                ),
                "session_reference_val": (
                    session_val if session_levels_valid else None
                ),
                "breakout_accepted": breakout_accepted,
                "breakout_direction": breakout_direction,
                "price_breakout_direction": (
                    price_breakout_direction
                ),
            },

            "strategies": results,

            "risk_validation": risk_validation,

            "data_notes": [
                "Mean reversion uses lifetime volume profile levels.",
                "Trend following uses the previous completed session's frozen value area.",
                "Breakout acceptance requires engine confirmation and alignment with the frozen session reference.",
                "Without valid frozen session levels, trend-following breakout confirmation is unavailable.",
                "Only newly completed-bar divergence results are used.",
                "Bullish reversal requires proximity to VAL, bullish divergence and buying absorption.",
                "Bearish reversal requires proximity to VAH, bearish divergence and selling absorption.",
                "CVD direction is based on cumulative delta.",
                "Footprint direction is based on total footprint delta.",
                "Trend following also requires aligned CVD and footprint.",
                "Risk validation is separate from strategy eligibility.",
                "Position sizing requires verified account and instrument specifications.",
                "Signal score measures confirmation strength, not win probability.",
                "Automatic alerts require both signal eligibility and risk approval.",
                "This integration does not execute or submit trades.",
                "Strategy eligibility is not a guaranteed trading signal.",
            ],
        }

        # 15. Score the completed strategy evaluation
        evaluation_result["signal_score"] = (
            self.signal_scorer.evaluate(evaluation_result)
        )

        # Enforce that the risk plan points in the same direction as the
        # scored setup. RiskManager validates price geometry, not signal
        # direction, so this cross-check belongs in the integration layer.
        signal_direction = evaluation_result["signal_score"].get("direction")
        expected_risk_side = self._risk_side_for_direction(signal_direction)
        approved_risk_side = risk_validation.get("side")

        if (
            expected_risk_side is not None
            and risk_validation.get("approved") is True
            and (
                not isinstance(approved_risk_side, str)
                or approved_risk_side.strip().lower() != expected_risk_side
            )
        ):
            risk_validation["approved"] = False
            risk_validation["status"] = "rejected"
            risk_validation["direction_match"] = False
            risk_validation["message"] = (
                "Risk-approved side does not match the strategy signal direction."
            )
            evaluation_result["signal_score"]["eligible"] = False
            evaluation_result["signal_score"]["risk_approved"] = False
            evaluation_result["signal_score"]["message"] = (
                "Signal direction and risk-approved side do not match."
            )
        else:
            risk_validation["direction_match"] = (
                expected_risk_side is not None
                and isinstance(approved_risk_side, str)
                and approved_risk_side.strip().lower() == expected_risk_side
            )

        # 16. Create alerts for eligible, risk-approved strategies
        evaluation_result["alerts"] = (
            self._create_eligible_alerts(
                analysis=analysis,
                strategies=results,
                risk_validation=risk_validation,
                signal_score=evaluation_result["signal_score"],
                persist=persist_alerts,
            )
        )

        evaluation_result["alerts_persisted"] = persist_alerts

        return evaluation_result


strategy_integration = StrategyIntegration()
