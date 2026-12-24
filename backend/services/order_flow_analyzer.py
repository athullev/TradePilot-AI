
from datetime import datetime
from math import isfinite

from schemas.market_data import MarketEvent

from services.volume_profile import VolumeProfile
from services.cvd_engine import CVDEngine
from services.footprint_engine import FootprintEngine
from services.absorption_engine import AbsorptionEngine
from services.tape_speed_engine import TapeSpeedEngine
from services.big_order_engine import BigOrderEngine
from services.market_regime import MarketRegimeClassifier
from services.cvd_divergence_engine import CVDivergenceEngine
from services.market_bar_builder import MarketBarBuilder
from services.breakout_acceptance import BreakoutAcceptanceEngine
from services.session_value_area_manager import SessionValueAreaManager


class OrderFlowAnalyzer:
    """
    Unified TradePilot AI order-flow analyzer.

    Lifetime Volume Profile:
        Used for existing market regime and analytics calculations.

    Session Value Area:
        Maintains daily profiles (UTC days, or the CME trading day for
        futures analyzers created by OrderFlowManager) and freezes completed session
        VAH/VAL for the next session's breakout evaluation.

    Completed bars:
        Update CVD divergence and breakout acceptance.
    """

    def __init__(
        self,
        tick_size: float = 1.0,
        value_area_percentage: float = 70.0,
        transition_buffer: float = 1.0,
        big_order_lookback: int = 50,
        big_order_multiplier: float = 3.0,
        divergence_left_bars: int = 3,
        divergence_right_bars: int = 3,
        divergence_minimum_swing_difference: float = 0.0,
        timeframe_seconds: int = 60,
        breakout_required_closes: int = 2,
        session_rule: str = "utc"
    ):
        self.volume_profile = VolumeProfile(
            tick_size=tick_size,
            value_area_percentage=value_area_percentage
        )

        self.session_value_area_manager = SessionValueAreaManager(
            tick_size=tick_size,
            value_area_percentage=value_area_percentage,
            session_rule=session_rule
        )

        self.cvd_engine = CVDEngine()
        self.footprint_engine = FootprintEngine(tick_size=tick_size)
        self.absorption_engine = AbsorptionEngine()
        self.tape_speed_engine = TapeSpeedEngine()

        self.big_order_engine = BigOrderEngine(
            lookback=big_order_lookback,
            volume_multiplier=big_order_multiplier
        )

        self.regime_classifier = MarketRegimeClassifier(
            transition_buffer=transition_buffer
        )

        self.market_bar_builder = MarketBarBuilder(
            timeframe_seconds=timeframe_seconds
        )

        self.cvd_divergence_engine = CVDivergenceEngine(
            left_bars=divergence_left_bars,
            right_bars=divergence_right_bars,
            minimum_swing_difference=divergence_minimum_swing_difference
        )

        self.breakout_acceptance_engine = BreakoutAcceptanceEngine(
            required_closes=breakout_required_closes
        )

        self.processed_trade_count = 0
        self.processed_bar_count = 0
        self.current_price = None
        self.latest_divergence = None
        self.latest_breakout_acceptance = None

    def validate_trade(self, event: MarketEvent) -> None:
        """
        Raise ValueError if any engine would reject this trade.

        Runs every check the engines perform, including event ordering,
        without changing any state. process_trade calls this first, so a
        rejected trade never leaves the analyzer partially updated.
        """

        event_type = self._get_value(event.event_type)

        if event_type != "trade":
            raise ValueError(
                "Order Flow Analyzer only accepts trade events."
            )

        price = event.last_price

        if (
            not isinstance(price, (int, float))
            or isinstance(price, bool)
            or not isfinite(price)
            or price <= 0
        ):
            raise ValueError("Trade price must be greater than zero.")

        if event.volume is None:
            raise ValueError("Trade volume is unavailable.")

        if (
            not isinstance(event.volume, (int, float))
            or isinstance(event.volume, bool)
            or not isfinite(event.volume)
        ):
            raise ValueError("Trade volume must be a finite number.")

        if event.volume < 0:
            raise ValueError("Trade volume cannot be negative.")

        if self._get_value(event.aggressor_side) not in (
            "buy",
            "sell",
            "unknown",
        ):
            raise ValueError("Unsupported aggressor side.")

        if (
            not isinstance(event.timestamp, datetime)
            or event.timestamp.tzinfo is None
        ):
            raise ValueError("Trade timestamp must include a timezone.")

        self.market_bar_builder.validate_trade_order(event)

        self.session_value_area_manager.validate_trade(
            timestamp=event.timestamp,
            price=event.last_price,
            volume=event.volume,
        )

    def process_trade(self, event: MarketEvent) -> dict:
        """Process one trade through all order-flow engines."""

        # Reject invalid or out-of-order trades before any engine
        # state is changed.
        self.validate_trade(event)

        self.current_price = float(event.last_price)

        # Capture the reference active before this trade.
        # This is important when the trade starts a new UTC session.
        active_reference = (
            self.session_value_area_manager.get_reference_levels()
        )

        # 1. Lifetime Volume Profile
        self.volume_profile.add_trade(
            price=event.last_price,
            volume=event.volume
        )

        # 2. Cumulative Volume Delta
        cvd_result = self.cvd_engine.process_trade(event)

        # 3. Footprint
        footprint_result = self.footprint_engine.process_trade(event)

        # 4. Absorption and Exhaustion
        absorption_result = self.absorption_engine.process_trade(event)

        # 5. Tape Speed
        tape_speed_result = self.tape_speed_engine.process_trade(event)

        # 6. Big Order Detection
        big_order_result = self.big_order_engine.process_trade(event)

        self.processed_trade_count += 1

        # 7. Build time-based market bars
        bar_result = self.market_bar_builder.process_trade(event)

        completed_bar = bar_result["completed_bar"]

        # 8. Update the session profile.
        # If this trade starts a new UTC day, the previous session
        # is frozen before this trade enters the new profile.
        session_summary = self.session_value_area_manager.process_trade(
            timestamp=event.timestamp,
            price=event.last_price,
            volume=event.volume
        )

        divergence_result = None
        breakout_result = None

        # 9. Process completed bars only.
        if completed_bar is not None:

            # CVD divergence
            divergence_result = self.process_bar(
                price=completed_bar["close"],
                cumulative_delta=completed_bar["cumulative_delta"]
            )

            # Breakout acceptance against the reference that was
            # active during the completed bar's session.
            if active_reference is not None:
                vah = active_reference["vah"]
                val = active_reference["val"]

                if (
                    vah is not None
                    and val is not None
                    and vah > val
                ):
                    breakout_result = (
                        self.breakout_acceptance_engine.process_bar(
                            bar=completed_bar,
                            vah=vah,
                            val=val
                        )
                    )

                    self.latest_breakout_acceptance = breakout_result

                else:
                    breakout_result = {
                        "status": "invalid_reference",
                        "breakout_accepted": False,
                        "direction": None,
                        "message": "Session reference levels are invalid."
                    }

            else:
                breakout_result = {
                    "status": "insufficient_data",
                    "breakout_accepted": False,
                    "direction": None,
                    "message": (
                        "No completed previous session is available "
                        "for breakout reference levels."
                    )
                }

        # 10. Lifetime Volume Profile levels
        value_area = self.volume_profile.get_value_area()

        vah = value_area["vah"]
        val = value_area["val"]
        poc = self.volume_profile.get_poc()

        # 11. Market Regime continues using lifetime profile.
        regime_result = None

        if (
            vah is not None
            and val is not None
            and vah > val
        ):
            regime_result = self.regime_classifier.classify(
                current_price=self.current_price,
                vah=vah,
                val=val
            )

        return {
            "status": "analysed",
            "symbol": self._get_value(event.symbol),
            "market_type": self._get_value(event.market_type),
            "current_price": self.current_price,
            "processed_trade_count": self.processed_trade_count,

            "volume_profile": {
                "poc": poc,
                "vah": vah,
                "val": val,
                "total_volume": self.volume_profile.get_total_volume()
            },

            "session_reference": session_summary,

            "cvd": cvd_result,
            "footprint": footprint_result,
            "absorption": absorption_result,
            "tape_speed": tape_speed_result,
            "big_order": big_order_result,
            "market_regime": regime_result,

            "market_bar": {
                "current_bar": bar_result["current_bar"],
                "completed_bar": completed_bar
            },

            "bar_divergence_result": divergence_result,
            "cvd_divergence": self.latest_divergence,

            "breakout_acceptance_result": breakout_result,
            "breakout_acceptance": (
                self.breakout_acceptance_engine.get_summary()
            )
        }

    def process_bar(
        self,
        price: float,
        cumulative_delta: float
    ) -> dict:
        """Process one completed bar for CVD divergence."""

        result = self.cvd_divergence_engine.process(
            price=price,
            cumulative_delta=cumulative_delta
        )

        self.processed_bar_count += 1

        if result["divergence"] is not None:
            self.latest_divergence = result["divergence"]

        return {
            "status": result["status"],
            "bar_count": self.processed_bar_count,
            "divergence": result["divergence"],
            "latest_divergence": self.latest_divergence
        }

    def get_summary(self) -> dict:
        """Return a snapshot of current analysis state."""

        return {
            "processed_trade_count": self.processed_trade_count,
            "processed_bar_count": self.processed_bar_count,
            "current_price": self.current_price,

            "volume_profile": self.volume_profile.get_profile(),

            "session_reference": (
                self.session_value_area_manager.get_summary()
            ),

            "cvd": self.cvd_engine.get_summary(),
            "big_order": self.big_order_engine.get_summary(),

            "market_bar_builder": self.market_bar_builder.get_summary(),

            "cvd_divergence": self.cvd_divergence_engine.get_summary(),
            "latest_divergence": self.latest_divergence,

            "breakout_acceptance": (
                self.breakout_acceptance_engine.get_summary()
            ),
            "latest_breakout_acceptance": (
                self.latest_breakout_acceptance
            )
        }

    def reset(self):
        """Reset all analysis engines and stored state."""

        self.volume_profile.volume_at_price.clear()
        self.session_value_area_manager.reset()

        self.cvd_engine.reset()
        self.footprint_engine.reset()
        self.absorption_engine.reset()
        self.tape_speed_engine.reset()
        self.big_order_engine.reset()

        self.market_bar_builder.reset()
        self.cvd_divergence_engine.reset()
        self.breakout_acceptance_engine.reset()

        self.processed_trade_count = 0
        self.processed_bar_count = 0
        self.current_price = None
        self.latest_divergence = None
        self.latest_breakout_acceptance = None

    @staticmethod
    def _get_value(value):
        return value.value if hasattr(value, "value") else value
