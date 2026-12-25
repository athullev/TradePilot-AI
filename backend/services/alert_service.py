
from datetime import datetime, timezone
import hashlib
import json

from services.market_data_store import (
    save_strategy_alert,
    get_strategy_alerts,
    acknowledge_strategy_alert,
)


def create_strategy_alert(strategy_evaluation: dict):
    """
    Create an alert only when the strategy evaluation
    contains an eligible, risk-approved trading setup.
    """

    if not isinstance(strategy_evaluation, dict):
        raise ValueError("Strategy evaluation must be a dictionary.")

    if strategy_evaluation.get("status") != "evaluated":
        return {
            "status": "skipped",
            "message": "Strategy evaluation is not complete."
        }

    scorer = strategy_evaluation.get("signal_score", {})

    if not isinstance(scorer, dict):
        return {
            "status": "skipped",
            "message": "Signal score is unavailable."
        }

    if not scorer.get("eligible", False):
        return {
            "status": "skipped",
            "message": "Setup is not eligible for an alert."
        }

    if not scorer.get("risk_approved", False):
        return {
            "status": "skipped",
            "message": "Risk validation has not approved this setup."
        }

    symbol = strategy_evaluation.get("symbol")
    market_type = strategy_evaluation.get("market_type")
    strategy_results = strategy_evaluation.get("strategies", {})

    if not symbol or not market_type:
        return {
            "status": "skipped",
            "message": "Symbol or market type is missing."
        }

    if not isinstance(strategy_results, dict):
        return {
            "status": "skipped",
            "message": "Strategy results are unavailable."
        }

    created_alerts = []

    for strategy_name, result in strategy_results.items():

        if not isinstance(result, dict):
            continue

        if not result.get("eligible", False):
            continue

        direction = result.get("direction")

        if direction not in ("bullish", "bearish"):
            continue

        score = scorer.get("score")
        quality = scorer.get("setup_quality")

        message = (
            f"{strategy_name.replace('_', ' ').title()} setup detected "
            f"for {symbol}: {direction.upper()} "
            f"with a score of {score}/100."
        )

        payload = {
            "strategy_evaluation": strategy_evaluation,
            "strategy": strategy_name,
            "direction": direction,
            "score": score,
            "setup_quality": quality,
        }

        # Prevent duplicate alerts for the same setup evaluation.
        dedupe_source = {
            "symbol": symbol,
            "market_type": market_type,
            "strategy": strategy_name,
            "direction": direction,
            "score": score,
            "timestamp": strategy_evaluation.get(
                "timestamp",
                datetime.now(timezone.utc).isoformat()
            ),
        }

        dedupe_key = hashlib.sha256(
            json.dumps(dedupe_source, sort_keys=True).encode("utf-8")
        ).hexdigest()

        saved = save_strategy_alert(
            symbol=symbol,
            market_type=market_type,
            strategy=strategy_name,
            direction=direction,
            score=score,
            setup_quality=quality,
            message=message,
            payload=payload,
            dedupe_key=dedupe_key,
        )

        created_alerts.append(saved)

    return {
        "status": "success",
        "symbol": symbol,
        "alerts_processed": len(created_alerts),
        "alerts": created_alerts,
    }


def list_alerts(
    symbol: str | None = None,
    status: str | None = None,
    limit: int = 100,
):
    return get_strategy_alerts(
        symbol=symbol,
        status=status,
        limit=limit,
    )


def acknowledge_alert(alert_id: int):
    if not isinstance(alert_id, int) or isinstance(alert_id, bool) or alert_id < 1:
        raise ValueError("Alert ID must be a positive integer.")

    return acknowledge_strategy_alert(alert_id)
