
class StrategySignalScorer:
    """
    Scores strategy evidence from StrategyIntegration output.

    The score represents confirmation strength, not win probability.
    This module does not execute trades.
    """

    def __init__(self, minimum_score=60):
        if (
            not isinstance(minimum_score, int)
            or isinstance(minimum_score, bool)
            or not 0 <= minimum_score <= 100
        ):
            raise ValueError("minimum_score must be an integer from 0 to 100.")

        self.minimum_score = minimum_score

        self.weights = {
            "cvd_divergence": 20,
            "value_area_location": 10,
            "footprint_alignment": 15,
            "cvd_alignment": 10,
            "absorption_confirmation": 20,
            "breakout_acceptance": 15,
            "large_order_confirmation": 10,
        }

    @staticmethod
    def _get_direction(confirmations):
        divergence_direction = confirmations.get("divergence_direction")
        breakout_direction = confirmations.get("breakout_direction")

        if confirmations.get("breakout_accepted") is True:
            return breakout_direction

        if confirmations.get("cvd_divergence") is True:
            return divergence_direction

        if confirmations.get("near_val") is True:
            return "bullish"

        if confirmations.get("near_vah") is True:
            return "bearish"

        return None

    def evaluate(self, strategy_evaluation):
        if not isinstance(strategy_evaluation, dict):
            raise ValueError("Strategy evaluation must be a dictionary.")

        if strategy_evaluation.get("status") != "evaluated":
            return {
                "status": "insufficient_data",
                "score": 0,
                "max_score": 100,
                "setup_quality": "unavailable",
                "eligible": False,
                "direction": None,
                "confirmations": [],
                "missing_confirmations": list(self.weights.keys()),
                "message": "Strategy evaluation data is unavailable.",
            }

        confirmations = strategy_evaluation.get("confirmations", {})

        if not isinstance(confirmations, dict):
            confirmations = {}

        score = 0
        detected = []
        missing = []

        direction = self._get_direction(confirmations)

        cvd_direction = confirmations.get("cvd_direction")
        footprint_direction = confirmations.get("footprint_direction")
        divergence_direction = confirmations.get("divergence_direction")

        # 1. CVD divergence
        if (
            confirmations.get("cvd_divergence") is True
            and divergence_direction in ("bullish", "bearish")
        ):
            score += self.weights["cvd_divergence"]
            detected.append("cvd_divergence")
        else:
            missing.append("cvd_divergence")

        # 2. Value area location
        if (
            confirmations.get("near_vah") is True
            or confirmations.get("near_val") is True
        ):
            score += self.weights["value_area_location"]
            detected.append("value_area_location")
        else:
            missing.append("value_area_location")

        # 3. Footprint direction must align with setup direction
        if (
            direction in ("bullish", "bearish")
            and footprint_direction == direction
        ):
            score += self.weights["footprint_alignment"]
            detected.append("footprint_alignment")
        else:
            missing.append("footprint_alignment")

        # 4. CVD direction must align with setup direction
        if (
            direction in ("bullish", "bearish")
            and cvd_direction == direction
        ):
            score += self.weights["cvd_alignment"]
            detected.append("cvd_alignment")
        else:
            missing.append("cvd_alignment")

        # 5. Direction-specific absorption
        absorption_confirmed = (
            direction == "bullish"
            and confirmations.get("buying_absorption") is True
        ) or (
            direction == "bearish"
            and confirmations.get("selling_absorption") is True
        )

        if absorption_confirmed:
            score += self.weights["absorption_confirmation"]
            detected.append("absorption_confirmation")
        else:
            missing.append("absorption_confirmation")

        # 6. Confirmed breakout acceptance
        breakout_confirmed = (
            confirmations.get("breakout_accepted") is True
            and confirmations.get("breakout_direction")
            in ("bullish", "bearish")
            and confirmations.get("breakout_direction") == direction
        )

        if breakout_confirmed:
            score += self.weights["breakout_acceptance"]
            detected.append("breakout_acceptance")
        else:
            missing.append("breakout_acceptance")

        # 7. Large order confirmation
        if confirmations.get("large_order_detected") is True:
            score += self.weights["large_order_confirmation"]
            detected.append("large_order_confirmation")
        else:
            missing.append("large_order_confirmation")

        # Detect conflicting directional evidence
        direction_conflict = (
            confirmations.get("cvd_divergence") is True
            and confirmations.get("breakout_accepted") is True
            and divergence_direction in ("bullish", "bearish")
            and confirmations.get("breakout_direction")
            in ("bullish", "bearish")
            and divergence_direction
            != confirmations.get("breakout_direction")
        )

        risk_validation = strategy_evaluation.get(
            "risk_validation", {}
        )

        if not isinstance(risk_validation, dict):
            risk_validation = {}

        risk_approved = risk_validation.get("approved") is True

        # Setup quality is based on evidence score, not probability.
        if score >= 70:
            setup_quality = "strong"
        elif score >= 40:
            setup_quality = "moderate"
        else:
            setup_quality = "weak"

        eligible = (
            score >= self.minimum_score
            and direction in ("bullish", "bearish")
            and risk_approved
            and not direction_conflict
        )

        if direction_conflict:
            message = "Conflicting breakout and divergence directions."
        elif not risk_approved:
            message = "Risk validation has not approved this setup."
        elif direction is None:
            message = "No clear directional setup is available."
        elif not eligible:
            message = "Confirmation score is below the eligibility threshold."
        else:
            message = "Setup passed the configured evidence and risk checks."

        return {
            "status": "evaluated",
            "score": score,
            "max_score": 100,
            "minimum_score": self.minimum_score,
            "setup_quality": setup_quality,
            "eligible": eligible,
            "direction": direction,
            "direction_conflict": direction_conflict,
            "risk_approved": risk_approved,
            "confirmations": detected,
            "missing_confirmations": missing,
            "message": message,
            "data_notes": [
                "Score measures confirmation strength, not win probability.",
                "Risk approval is required for setup eligibility.",
                "Missing evidence does not receive points.",
                "This scorer does not execute trades.",
            ],
        }


strategy_signal_scorer = StrategySignalScorer()
