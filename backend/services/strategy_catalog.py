"""
Read-only description of the strategies the StrategyEngine evaluates.

Contains rules and data requirements only. There is deliberately no
win rate, profit factor or other performance figure: no backtest or live
performance record exists, and none is invented.
"""

PERFORMANCE_NOTE = (
    "No backtest or live performance data exists for this strategy. "
    "Confirmation scores are setup-quality checks, not probabilities "
    "of profit."
)

CFD_UNAVAILABLE_REASON = (
    "Requires genuine trade-level data (volume and aggressor side). "
    "MT5 supplies CFD quotes only."
)

FUTURES_NO_FEED_REASON = (
    "Requires a genuine futures trade feed. None is connected; trades "
    "can only be posted to the API manually."
)

_STRATEGIES = (
    {
        "id": "mean_reversion",
        "name": "Mean Reversion",
        "description": (
            "Fades a probe of the value-area extreme in a balanced market "
            "when order flow confirms the rejection."
        ),
        "rules": [
            "Price is within 10% of the value-area width of VAH or VAL "
            "(either side).",
            "Completed-bar CVD divergence in the reversal direction.",
            "Absorption against the probe (buying absorption at VAL, "
            "selling absorption at VAH).",
        ],
        "required_data": ["value_area", "cvd", "absorption"],
    },
    {
        "id": "trend_following",
        "name": "Trend Following",
        "description": (
            "Joins an accepted breakout from the prior session value area "
            "when order flow agrees with the direction."
        ),
        "rules": [
            "Price outside the value area (imbalanced market).",
            "Breakout accepted by consecutive closes beyond VAH or VAL.",
            "CVD direction aligned with the breakout.",
            "Footprint delta aligned with the breakout.",
        ],
        "required_data": ["session_value_area", "cvd", "footprint", "breakout_acceptance"],
    },
    {
        "id": "momentum_squeeze",
        "name": "Momentum Squeeze",
        "description": (
            "Follows a burst of fast tape with large aggressive orders in "
            "one direction."
        ),
        "rules": [
            "Tape speed at or above the minimum trades per second.",
            "A large order with a known aggressor side.",
            "Footprint delta in the same direction.",
        ],
        "required_data": ["tape_speed", "big_order", "footprint"],
    },
)


def strategy_catalog() -> dict:
    strategies = []

    for strategy in _STRATEGIES:
        strategies.append({
            **strategy,
            "rules": list(strategy["rules"]),
            "required_data": list(strategy["required_data"]),
            "requires_trade_data": True,
            "availability": {
                "NASDAQ_CFD": {"available": False, "reason": CFD_UNAVAILABLE_REASON},
                "US30_CFD": {"available": False, "reason": CFD_UNAVAILABLE_REASON},
                "NQ": {"available": False, "reason": FUTURES_NO_FEED_REASON},
                "YM": {"available": False, "reason": FUTURES_NO_FEED_REASON},
            },
            "performance": None,
            "performance_note": PERFORMANCE_NOTE,
        })

    return {
        "status": "success",
        "count": len(strategies),
        "strategies": strategies,
        "note": (
            "Strategies evaluate setup eligibility only. TradePilot never "
            "places broker orders."
        ),
    }
