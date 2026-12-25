
import pytest

from services.strategy_signal_scorer import StrategySignalScorer


@pytest.fixture
def scorer():
    return StrategySignalScorer()


def sample_evaluation():
    return {
        "status": "evaluated",
        "symbol": "NQ",
        "market_type": "futures",
        "current_price": 21500.0,
        "confirmations": {
            "cvd_direction": "bullish",
            "footprint_direction": "bullish",
            "cvd_divergence": True,
            "divergence_direction": "bullish",
            "near_vah": False,
            "near_val": True,
            "buying_absorption": True,
            "selling_absorption": False,
            "breakout_accepted": False,
            "breakout_direction": None,
            "large_order_detected": True,
        },
        "risk_validation": {
            "status": "approved",
            "approved": True,
        },
    }


def test_full_confirmations_produce_maximum_score(scorer):
    result = scorer.evaluate(sample_evaluation())

    assert result["score"] == 85
    assert result["setup_quality"] == "strong"
    assert result["eligible"] is True
    assert result["direction"] == "bullish"
    assert result["risk_approved"] is True


def test_missing_risk_approval_prevents_eligibility(scorer):
    analysis = sample_evaluation()
    analysis["risk_validation"]["approved"] = False

    result = scorer.evaluate(analysis)

    assert result["score"] == 85
    assert result["eligible"] is False
    assert result["risk_approved"] is False


def test_insufficient_strategy_data_returns_unavailable(scorer):
    result = scorer.evaluate({
        "status": "insufficient_data",
    })

    assert result["status"] == "insufficient_data"
    assert result["score"] == 0
    assert result["eligible"] is False
    assert result["setup_quality"] == "unavailable"


def test_footprint_misalignment_does_not_receive_points(scorer):
    analysis = sample_evaluation()
    analysis["confirmations"]["footprint_direction"] = "bearish"

    result = scorer.evaluate(analysis)

    assert "footprint_alignment" not in result["confirmations"]
    assert "footprint_alignment" in result["missing_confirmations"]
    assert result["score"] == 70


def test_breakout_and_divergence_conflict_prevents_eligibility(scorer):
    analysis = sample_evaluation()
    analysis["confirmations"]["breakout_accepted"] = True
    analysis["confirmations"]["breakout_direction"] = "bearish"

    result = scorer.evaluate(analysis)

    assert result["direction_conflict"] is True
    assert result["eligible"] is False


def test_custom_minimum_score_is_respected():
    scorer = StrategySignalScorer(minimum_score=90)

    result = scorer.evaluate(sample_evaluation())

    assert result["score"] == 85
    assert result["eligible"] is False


def test_invalid_minimum_score_is_rejected():
    with pytest.raises(ValueError):
        StrategySignalScorer(minimum_score=101)


def test_non_dictionary_input_is_rejected(scorer):
    with pytest.raises(ValueError):
        scorer.evaluate("invalid")


def test_missing_direction_does_not_qualify(scorer):
    analysis = sample_evaluation()
    analysis["confirmations"]["cvd_divergence"] = False
    analysis["confirmations"]["near_val"] = False
    analysis["confirmations"]["near_vah"] = False

    result = scorer.evaluate(analysis)

    assert result["direction"] is None
    assert result["eligible"] is False
