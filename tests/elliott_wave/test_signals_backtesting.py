"""D7/D8 arithmetic fixtures and F-T13..F-T16 replay checks (SYNTHETIC)."""

from decimal import Decimal as D

import pytest

from services.elliott_wave import backtesting, signals
from services.elliott_wave.backtesting import Intent, SimConfig, simulate_intent
from services.elliott_wave.records import Bar
from services.elliott_wave.signals import ContractModel, CostModel, SetupContext, SetupPolicy

CONTRACT = ContractModel(tick_size=D("0.10"), value_per_tick_loss=D(2), value_per_tick_profit=D(2),
                         volume_min=D("0.1"), volume_max=D(100), volume_step=D("0.1"), verified=True)
COSTS = CostModel(fees_loss=D(2), fees_gain=D(2))


def test_d8_worked_arithmetic():
    risk = signals.one_lot_risk(1, D("110.10"), D("108.90"), D("112.50"), CONTRACT, COSTS)
    assert risk["loss"] == D(26) and risk["gain"] == D(46) and risk["reward_risk"] == D(46) / D(26)
    sized = signals.size_position(risk, CONTRACT, COSTS, D(50))
    assert sized["accepted"] and sized["lots"] == D("1.9") and sized["risk_cash"] == D("49.40")
    floor = signals.size_position(risk, CONTRACT, COSTS, D(50), min_reward_risk=D(2))
    assert not floor["accepted"] and "floor" in floor["reason"]


def test_sizing_disabled_and_never_rounds_up():
    risk = signals.one_lot_risk(1, D("110.10"), D("108.90"), D("112.50"), CONTRACT, COSTS)
    assert not signals.size_position(risk, CONTRACT, COSTS, None)["accepted"]
    assert not signals.size_position(risk, CONTRACT, COSTS, D(1))["accepted"]       # raw 0.038 < 0.1
    unverified = ContractModel(tick_size=D("0.1"), value_per_tick_loss=D(2), value_per_tick_profit=D(2))
    assert not signals.one_lot_risk(1, 110, 109, 112, unverified, COSTS)["valid"]
    nonlinear = ContractModel(tick_size=D("0.1"), value_per_tick_loss=D(2), value_per_tick_profit=D(2),
                              verified=True, linear=False)
    assert not signals.one_lot_risk(1, 110, 109, 112, nonlinear, COSTS)["valid"]


def test_wrong_side_stop_and_nonpositive_gain_rejected():
    assert not signals.one_lot_risk(1, 110, 111, 112, CONTRACT, COSTS)["valid"]
    assert not signals.one_lot_risk(1, D("110.0"), D(109), D("110.1"), CONTRACT, CostModel(fees_gain=D(5)))["valid"]


def test_round_outward():
    assert signals.round_outward(D("104.87"), 1, D("0.1")) == D("104.8")
    assert signals.round_outward(D("104.81"), -1, D("0.1")) == D("104.9")


def _prefix(**over):
    c = {"id": "cand", "profile": "CLASSIC_PROFILE", "template": "C01", "family": "IMPULSE", "stage": 2,
         "direction_first_leg": "UP", "lifecycle": "DEVELOPING",
         "labels": [{"label": "0", "price": 100.0, "pivot_id": "a"}, {"label": "1", "price": 120.0, "pivot_id": "b"},
                    {"label": "2", "price": 110.0, "pivot_id": "c"}],
         "findings": [], "children": [{"status": "VERIFIED"}, {"status": "VERIFIED"}, None],
         "invalidations": [{"rule_id": "ORIGIN2", "level": 100.0, "side": "below"}],
         "fibonacci": [{"state": "PENDING", "target_leg": "3", "target_raw": "142.36", "evidence_id": "F03:1.618"},
                       {"state": "PENDING", "target_leg": "3", "target_raw": "130", "evidence_id": "F03:1"}],
         "channels": [{"construction": "K1"}]}
    c.update(over)
    return c


GOOD = SetupContext(stream_clean=True, profile_verified=True, higher_context="ALIGNED", lower_turn_confirmed=True)


def _bars(closes, start=10):
    return [{"index": start + i, "time": i, "close": c, "high": c + 0.5, "low": c - 0.5} for i, c in enumerate(closes)]


def test_third_leg_qualifies_on_fresh_crossing_only():
    out = signals.evaluate_third_leg(_prefix(), _bars([115, 118, 121]), GOOD, SetupPolicy(), 0.1)
    assert out["outcome"] == "SIMULATED_QUALIFIED" and out["trigger"]["index"] == 12
    assert out["plan"]["stop"] == 109.9 and out["plan"]["target"] == 130.0 and out["plan"]["filled"] is False
    # Already beyond P1 at the first knowable close: not fresh -> watch.
    stale = signals.evaluate_third_leg(_prefix(), _bars([121, 122]), GOOD, SetupPolicy(), 0.1)
    assert stale["outcome"] == "WATCH"


def test_third_leg_cancel_expire_and_reject_paths():
    assert signals.evaluate_third_leg(_prefix(), _bars([112, 109]), GOOD, SetupPolicy(), 0.1)["outcome"] == "CANCELLED"
    assert signals.evaluate_third_leg(_prefix(), _bars([115] * 4), GOOD, SetupPolicy(expiry_bars=3), 0.1)["outcome"] == "EXPIRED"
    disputed = _prefix(findings=[{"rule_id": "C14", "decision": "DISPUTED"}])
    r = signals.evaluate_third_leg(disputed, _bars([115, 121]), GOOD, SetupPolicy(), 0.1)
    assert r["outcome"] == "REJECT" and any(t["test"] == "NO_DISPUTE" for t in r["rejected_tests"])
    no_ctx = SetupContext(stream_clean=True, profile_verified=True, higher_context="NOT_AVAILABLE",
                          lower_turn_confirmed=True)
    assert signals.evaluate_third_leg(_prefix(), _bars([115, 121]), no_ctx, SetupPolicy(), 0.1)["outcome"] == "WATCH"
    assert signals.evaluate_third_leg(_prefix(stage=3), [], GOOD, SetupPolicy(), 0.1)["outcome"] == "REJECT"


def test_sizing_rejection_reaches_decision():
    out = signals.evaluate_third_leg(_prefix(), _bars([115, 121]), GOOD, SetupPolicy(budget_cash=D(1)), 0.1,
                                     contract=CONTRACT, costs=COSTS)
    assert out["outcome"] == "REJECT" and "volume_min" in out["reason"]


# ---------------------------------------------------------------- replay

def B(i, o, h, l, c, spread=0):
    return Bar(index=i, time=i * 60, open=o, high=h, low=l, close=c, spread_points=spread, available_at=(i + 1) * 60)


def test_f_t14_ambiguous_bar_stop_first_and_sensitivity():
    bars = [B(0, 100, 100.5, 99.5, 100), B(1, 100, 104, 97, 101)]
    intent = Intent("x", 0, 1, stop=98, target=103)
    primary = simulate_intent(intent, bars, 0.01, SimConfig())
    assert primary["exit_reason"] == "STOP_AMBIGUOUS" and primary["ambiguous"] and primary["exit"] == 98
    sens = simulate_intent(intent, bars, 0.01, SimConfig(ambiguity="TARGET_FIRST"))
    assert sens["exit_reason"] == "TARGET_AMBIGUOUS"


def test_f_t14_gap_through_stop_fills_at_open():
    bars = [B(0, 100, 100.5, 99.5, 100), B(1, 100, 101, 99.5, 100.5), B(2, 95, 96, 94, 95)]
    r = simulate_intent(Intent("g", 0, 1, stop=98, target=103), bars, 0.01, SimConfig())
    assert r["exit_reason"] == "STOP_GAP" and r["exit"] == 95


def test_fill_is_next_open_not_signal_candle_and_modelled_ask():
    bars = [B(0, 100, 110, 90, 105), B(1, 101, 102, 100.5, 101.5, spread=20), B(2, 101.5, 103.5, 101, 103)]
    r = simulate_intent(Intent("n", 0, 1, stop=99, target=103), bars, 0.01, SimConfig(point=0.01))
    assert r["entry"] == pytest.approx(101.2) and r["exit_reason"] == "TARGET" and r["exit"] == 103


def test_open_position_marked_not_counted():
    bars = [B(0, 100, 100.5, 99.5, 100), B(1, 100, 101, 99.5, 100.5)]
    r = simulate_intent(Intent("o", 0, 1, stop=90, target=120), bars, 0.01, SimConfig())
    assert r["state"] == "OPEN_AT_END"
    assert backtesting.performance([r])["N"] == 0


def test_f_t16_metrics():
    trades = [{"state": "CLOSED", "pnl": 20, "planned_risk": 10, "entry_time": 0, "exit_time": 60},
              {"state": "CLOSED", "pnl": -10, "planned_risk": 10, "entry_time": 0, "exit_time": 120},
              {"state": "CLOSED", "pnl": 0, "planned_risk": 10, "entry_time": 0, "exit_time": 180}]
    m = backtesting.performance(trades, equity=[100, 120, 110, 110])
    assert m["win_rate"] == pytest.approx(1 / 3) and m["zero"] == 1 and m["profit_factor"] == 2
    assert m["expectancy"] == pytest.approx(10 / 3) and m["mean_r"] == pytest.approx(1 / 3)
    assert m["avg_holding_seconds"] == 120 and m["max_drawdown"] == pytest.approx(10 / 120) and m["max_drawdown_abs"] == 10
    assert backtesting.performance([])["win_rate"] is None


def test_walk_forward_is_chronological_with_embargo_and_holdout():
    wf = backtesting.walk_forward_folds(1000, train=300, validation=100, test=100, embargo=10, holdout=100)
    for f in wf["folds"]:
        assert f["train"][1] + 10 == f["validation"][0] and f["validation"][1] + 10 == f["test"][0]
        assert f["test"][1] <= 900
    assert wf["holdout"] == (900, 1000)


def test_regime_labels_causal():
    closes = [100 + i for i in range(40)]
    a = backtesting.regime_labels(closes, 5, 10)
    b = backtesting.regime_labels(closes[:30] + [0] * 10, 5, 10)
    assert a[:30] == b[:30]          # labels at i never depend on closes after i
    assert a[-1] in ("BULLISH", "SIDEWAYS")


def test_replay_only_releases_known_bars():
    bars = [B(i, 100, 101, 99, 100) for i in range(5)]
    seen = []
    for _, n in backtesting.replay(bars, lambda prefix, as_of: (len(prefix), max(b.available_at for b in prefix) <= as_of)):
        seen.append(n)
    assert [s[0] for s in seen] == [1, 2, 3, 4, 5] and all(s[1] for s in seen)
