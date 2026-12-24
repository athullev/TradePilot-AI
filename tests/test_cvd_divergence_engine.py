
import pytest

from services.cvd_divergence_engine import CVDivergenceEngine


def feed_prices(engine, prices, cvd_values):
    results = []

    for price, cvd in zip(prices, cvd_values):
        results.append(engine.process(price, cvd))

    return results


def test_engine_initialization():
    engine = CVDivergenceEngine()

    assert engine.processed_bars == 0
    assert engine.last_signal is None


def test_invalid_left_bars():
    with pytest.raises(ValueError):
        CVDivergenceEngine(left_bars=0)


def test_invalid_right_bars():
    with pytest.raises(ValueError):
        CVDivergenceEngine(right_bars=0)


def test_invalid_swing_difference():
    with pytest.raises(ValueError):
        CVDivergenceEngine(minimum_swing_difference=-1)


def test_waits_for_swing_confirmation():
    engine = CVDivergenceEngine(left_bars=2, right_bars=2)

    result = engine.process(100, 10)

    assert result["status"] == "waiting_for_swing"


def test_bullish_divergence_detection():
    engine = CVDivergenceEngine(left_bars=1, right_bars=1)

    prices = [105, 100, 104, 98, 103]
    cvd_values = [50, 20, 40, 30, 45]

    results = feed_prices(engine, prices, cvd_values)

    detected = [
        result for result in results
        if result["divergence"] is not None
    ]

    assert len(detected) == 1
    assert detected[0]["divergence"]["type"] == "bullish_divergence"


def test_bearish_divergence_detection():
    engine = CVDivergenceEngine(left_bars=1, right_bars=1)

    prices = [95, 100, 96, 105, 97]
    cvd_values = [20, 50, 35, 40, 25]

    results = feed_prices(engine, prices, cvd_values)

    detected = [
        result for result in results
        if result["divergence"] is not None
    ]

    assert len(detected) == 1
    assert detected[0]["divergence"]["type"] == "bearish_divergence"


def test_no_bullish_divergence_when_cvd_also_falls():
    engine = CVDivergenceEngine(left_bars=1, right_bars=1)

    prices = [105, 100, 104, 98, 103]
    cvd_values = [50, 40, 45, 20, 30]

    results = feed_prices(engine, prices, cvd_values)

    assert not any(
        result["divergence"]
        and result["divergence"]["type"] == "bullish_divergence"
        for result in results
    )


def test_no_bearish_divergence_when_cvd_also_rises():
    engine = CVDivergenceEngine(left_bars=1, right_bars=1)

    prices = [95, 100, 96, 105, 97]
    cvd_values = [20, 30, 25, 40, 35]

    results = feed_prices(engine, prices, cvd_values)

    assert not any(
        result["divergence"]
        and result["divergence"]["type"] == "bearish_divergence"
        for result in results
    )


def test_equal_price_swing_does_not_confirm_bullish_divergence():
    engine = CVDivergenceEngine(left_bars=1, right_bars=1)

    prices = [105, 100, 104, 100, 103]
    cvd_values = [50, 20, 40, 30, 45]

    results = feed_prices(engine, prices, cvd_values)

    assert not any(
        result["divergence"]
        and result["divergence"]["type"] == "bullish_divergence"
        for result in results
    )


def test_minimum_swing_difference():
    engine = CVDivergenceEngine(
        left_bars=1,
        right_bars=1,
        minimum_swing_difference=5
    )

    # Price moves from a swing low of 100 to a lower low of 94.
    # Difference = 6, which exceeds the minimum threshold of 5.
    prices = [105, 100, 104, 94, 103]
    cvd_values = [50, 20, 40, 30, 45]

    results = feed_prices(engine, prices, cvd_values)

    assert any(
        result["divergence"]
        and result["divergence"]["type"] == "bullish_divergence"
        for result in results
    )


def test_invalid_price_is_rejected():
    engine = CVDivergenceEngine()

    with pytest.raises(ValueError):
        engine.process(-10, 20)


def test_invalid_cvd_is_rejected():
    engine = CVDivergenceEngine()

    with pytest.raises(ValueError):
        engine.process(100, float("nan"))


def test_reset_clears_engine():
    engine = CVDivergenceEngine()

    engine.process(100, 20)
    engine.reset()

    assert engine.processed_bars == 0
    assert engine.last_signal is None
    assert len(engine.window) == 0
    assert len(engine.price_lows) == 0
    assert len(engine.price_highs) == 0


def test_summary():
    engine = CVDivergenceEngine()

    engine.process(100, 20)
    summary = engine.get_summary()

    assert summary["processed_bars"] == 1
    assert summary["confirmed_price_lows"] == 0
    assert summary["confirmed_price_highs"] == 0
