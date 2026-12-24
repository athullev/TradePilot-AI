
import pytest

from services.market_regime import MarketRegimeClassifier


@pytest.fixture
def classifier():
    return MarketRegimeClassifier(transition_buffer=5.0)


def test_price_inside_value_area_is_balanced(classifier):
    result = classifier.classify(
        current_price=21500,
        vah=21550,
        val=21450
    )

    assert result["regime"] == "balanced"
    assert result["direction"] == "neutral"


def test_price_at_vah_is_balanced(classifier):
    result = classifier.classify(
        current_price=21550,
        vah=21550,
        val=21450
    )

    assert result["regime"] == "balanced"


def test_price_at_val_is_balanced(classifier):
    result = classifier.classify(
        current_price=21450,
        vah=21550,
        val=21450
    )

    assert result["regime"] == "balanced"


def test_price_above_vah_is_transition(classifier):
    result = classifier.classify(
        current_price=21553,
        vah=21550,
        val=21450
    )

    assert result["regime"] == "transition"
    assert result["direction"] == "bullish"


def test_price_below_val_is_transition(classifier):
    result = classifier.classify(
        current_price=21447,
        vah=21550,
        val=21450
    )

    assert result["regime"] == "transition"
    assert result["direction"] == "bearish"


def test_price_above_transition_buffer_is_bullish_imbalance(classifier):
    result = classifier.classify(
        current_price=21560,
        vah=21550,
        val=21450
    )

    assert result["regime"] == "imbalanced"
    assert result["direction"] == "bullish"


def test_price_below_transition_buffer_is_bearish_imbalance(classifier):
    result = classifier.classify(
        current_price=21440,
        vah=21550,
        val=21450
    )

    assert result["regime"] == "imbalanced"
    assert result["direction"] == "bearish"


def test_zero_transition_buffer():
    engine = MarketRegimeClassifier(transition_buffer=0)

    result = engine.classify(
        current_price=21551,
        vah=21550,
        val=21450
    )

    assert result["regime"] == "imbalanced"


def test_invalid_transition_buffer():
    with pytest.raises(ValueError):
        MarketRegimeClassifier(transition_buffer=-1)


@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan"), True])
def test_invalid_market_prices_are_rejected(classifier, value):
    with pytest.raises(ValueError):
        classifier.classify(
            current_price=value,
            vah=21550,
            val=21450
        )


def test_vah_must_be_greater_than_val(classifier):
    with pytest.raises(ValueError):
        classifier.classify(
            current_price=21500,
            vah=21450,
            val=21550
        )


def test_result_contains_market_information(classifier):
    result = classifier.classify(
        current_price=21500,
        vah=21550,
        val=21450
    )

    assert result["current_price"] == 21500
    assert result["vah"] == 21550
    assert result["val"] == 21450
    assert result["transition_buffer"] == 5.0
    assert "message" in result
