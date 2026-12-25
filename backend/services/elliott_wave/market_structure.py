"""
Causal swing detection (spec C3, D1, D2).

Every detector is a reducer: ``advance(bar)`` consumes one *completed* bar
and returns zero or more dated events. A confirmed pivot is append-only and
never moves. ``preview(bar)`` takes a forming bar and returns a disposable
overlay that never changes detector state.

Modes
- REVERSAL: tracks one running extreme; confirms it when a later close
  reverses by the threshold frozen when that extreme was set.
- HYBRID: REVERSAL plus the fractal L/R test on the extreme.
- FRACTAL: standalone fractal observations (strict left, weak right).

All thresholds are engineering proposals (class E), research-tagged and
uncalibrated: ATR period 14, multiplier per scale, min_ticks >= 1.
"""

from __future__ import annotations

import copy
import math
import statistics
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Sequence

from .numeric import to_ticks_lenient
from .records import Bar, Pivot, PivotKind, PivotStatus


# ---------------------------------------------------------------- volatility

def true_range(high: float, low: float, previous_close: Optional[float]) -> float:
    if previous_close is None:
        return high - low
    return max(high - low, abs(high - previous_close), abs(low - previous_close))


class WilderATR:
    """Wilder ATR over completed bars. ``value`` is ATR after the last bar."""

    def __init__(self, period: int = 14):
        if period < 1:
            raise ValueError("ATR period must be >= 1.")
        self.period = period
        self.previous_close: Optional[float] = None
        self._seed: List[float] = []
        self.value: Optional[float] = None

    def update(self, high: float, low: float, close: float) -> Optional[float]:
        if self.previous_close is None:
            # First bar has no valid previous close: it seeds the close only.
            self.previous_close = close
            return self.value
        tr = true_range(high, low, self.previous_close)
        self.previous_close = close
        if self.value is None:
            self._seed.append(tr)
            if len(self._seed) == self.period:
                self.value = sum(self._seed) / self.period
        else:
            self.value = ((self.period - 1) * self.value + tr) / self.period
        return self.value


def volatility_regime(atr_history: Sequence[float], window: int = 50) -> Optional[float]:
    """v = clip(A / median(prior m ATRs), 0.5, 2); None means WARMUP."""
    if len(atr_history) < window + 1:
        return None
    current = atr_history[-1]
    baseline = statistics.median(atr_history[-window - 1:-1])
    if baseline <= 0:
        return None
    return min(2.0, max(0.5, current / baseline))


# ---------------------------------------------------------------- config

@dataclass(frozen=True)
class DetectorConfig:
    scale: str = "S2"
    method: str = "REVERSAL"          # REVERSAL | HYBRID
    atr_period: int = 14
    atr_multiplier: float = 3.0       # a
    price_fraction: float = 0.0       # b (fraction, not percent)
    point_count: float = 0.0          # c, in broker points
    sqrt_regime: bool = False         # a*A*sqrt(v) mode
    regime_window: int = 50
    min_ticks: int = 2
    min_bars: int = 2
    min_leg_ticks: int = 0
    fractal_left: int = 2             # HYBRID only
    fractal_right: int = 2            # HYBRID only
    research_tag: str = "UNCALIBRATED_E_DEFAULT"

    def __post_init__(self):
        if self.method not in ("REVERSAL", "HYBRID"):
            raise ValueError(f"Unknown detector method {self.method!r}.")
        if self.min_ticks < 1:
            raise ValueError("min_ticks must be >= 1.")
        if self.min_bars < 0 or self.min_leg_ticks < 0:
            raise ValueError("min_bars and min_leg_ticks must be >= 0.")
        if self.fractal_left < 1 or self.fractal_right < 1:
            raise ValueError("Fractal L and R must be >= 1.")
        if self.atr_multiplier <= 0 and self.price_fraction <= 0 and self.point_count <= 0:
            raise ValueError("At least one threshold distance must be active.")

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


DEFAULT_SCALES = (
    DetectorConfig(scale="S1", atr_multiplier=1.5),
    DetectorConfig(scale="S2", atr_multiplier=3.0),
    DetectorConfig(scale="S3", atr_multiplier=6.0),
)


def threshold_ticks(cfg: DetectorConfig, atr_ticks: Optional[float], price_ticks: int,
                    point_in_ticks: float = 1.0, regime: Optional[float] = None,
                    trend_factor: float = 1.0) -> Optional[int]:
    """threshold = h * ceil(max(min_ticks*h, f*max(active distances)) / h), in ticks."""
    distances = []
    if cfg.atr_multiplier > 0:
        if atr_ticks is None:
            return None
        if cfg.sqrt_regime:
            if regime is None:
                return None
            distances.append(cfg.atr_multiplier * atr_ticks * math.sqrt(regime))
        else:
            distances.append(cfg.atr_multiplier * atr_ticks)
    if cfg.price_fraction > 0:
        distances.append(cfg.price_fraction * abs(price_ticks))
    if cfg.point_count > 0:
        distances.append(cfg.point_count * point_in_ticks)
    best = trend_factor * max(distances)
    # Guard float noise before ceil (e.g. 3.0000000001 -> 3).
    return int(max(cfg.min_ticks, math.ceil(round(best, 9))))


# ---------------------------------------------------------------- reversal / hybrid

@dataclass
class _Extreme:
    kind: str           # "HIGH" | "LOW"
    index: int
    price: int          # ticks
    threshold: Optional[int]
    atr: Optional[float]


@dataclass
class _ReversalState:
    bars: List[Dict[str, int]] = field(default_factory=list)  # all completed bars, in ticks
    atr_by_index: Dict[int, float] = field(default_factory=dict)
    atr_history: List[float] = field(default_factory=list)
    mode: str = "WARMUP"          # WARMUP | INIT | TRACK_HIGH | TRACK_LOW
    init_start: Optional[int] = None
    run_high: Optional[_Extreme] = None
    run_low: Optional[_Extreme] = None
    provisional: Optional[_Extreme] = None
    pivots: List[Pivot] = field(default_factory=list)
    log: List[Dict[str, Any]] = field(default_factory=list)


class ReversalDetector:
    """REVERSAL / HYBRID reducer for one stream and scale."""

    def __init__(self, cfg: DetectorConfig, stream_id: str, tick: float, point: Optional[float] = None):
        self.cfg = cfg
        self.stream_id = stream_id
        self.tick = float(tick)
        self.point_in_ticks = (float(point) / self.tick) if point else 1.0
        self._atr = WilderATR(cfg.atr_period)
        self.state = _ReversalState()

    # -- checkpointing (deterministic reducer state) --
    def checkpoint(self) -> Dict[str, Any]:
        return {"atr": copy.deepcopy(self._atr.__dict__), "state": copy.deepcopy(self.state)}

    def restore(self, checkpoint: Dict[str, Any]) -> None:
        self._atr.__dict__.update(copy.deepcopy(checkpoint["atr"]))
        self.state = copy.deepcopy(checkpoint["state"])

    @property
    def pivots(self) -> List[Pivot]:
        return list(self.state.pivots)

    def reset(self, reason: str) -> None:
        """Unexplained gap: rewarm. Confirmed pivots are kept (append-only)."""
        pivots = self.state.pivots
        log = self.state.log
        log.append({"event": "RESET", "reason": reason, "at_index": len(self.state.bars) - 1})
        self._atr = WilderATR(self.cfg.atr_period)
        self.state = _ReversalState(pivots=pivots, log=log)

    # -- helpers --
    def _threshold_for(self, index: int, price: int) -> (Optional[int], Optional[float]):
        atr = self.state.atr_by_index.get(index - 1)  # A = ATR_(i-1): no same-bar information
        regime = None
        if self.cfg.sqrt_regime:
            hist = [self.state.atr_by_index[k] for k in sorted(self.state.atr_by_index) if k <= index - 1]
            regime = volatility_regime(hist, self.cfg.regime_window)
        return threshold_ticks(self.cfg, atr, price, self.point_in_ticks, regime), atr

    def _make_extreme(self, kind: str, index: int) -> _Extreme:
        bar = self.state.bars[index]
        price = bar["h"] if kind == "HIGH" else bar["l"]
        threshold, atr = self._threshold_for(index, price)
        return _Extreme(kind, index, price, threshold, atr)

    def _fractal_ok(self, ext: _Extreme, j: int) -> bool:
        if self.cfg.method != "HYBRID":
            return True
        left, right = self.cfg.fractal_left, self.cfg.fractal_right
        i = ext.index
        if i - left < 0 or i + right > j:
            return False
        bars = self.state.bars
        if ext.kind == "HIGH":
            return all(bars[i]["h"] > bars[k]["h"] for k in range(i - left, i)) and \
                all(bars[i]["h"] >= bars[k]["h"] for k in range(i + 1, i + right + 1))
        return all(bars[i]["l"] < bars[k]["l"] for k in range(i - left, i)) and \
            all(bars[i]["l"] <= bars[k]["l"] for k in range(i + 1, i + right + 1))

    def _confirm(self, ext: _Extreme, j: int, time_of) -> Pivot:
        pivot = Pivot(
            id=f"{self.stream_id}:{self.cfg.scale}:{self.cfg.method}:{ext.kind}:{ext.index}",
            kind=PivotKind(ext.kind), index=ext.index, price_ticks=ext.price, known_at_index=j,
            status=PivotStatus.CONFIRMED, scale=self.cfg.scale, method=self.cfg.method,
            threshold_ticks=ext.threshold, atr_ticks=ext.atr,
            time=time_of(ext.index), confirmed_time=time_of(j, available=True),
        )
        self.state.pivots.append(pivot)
        return pivot

    def _opposite_after(self, kind: str, i: int, j: int) -> Optional[_Extreme]:
        """Earliest extreme of the opposite kind among known bars strictly after i through j."""
        if j <= i:
            return None
        bars = self.state.bars
        best = None
        for k in range(i + 1, j + 1):
            value = bars[k]["l"] if kind == "LOW" else bars[k]["h"]
            if best is None or (value < best[1] if kind == "LOW" else value > best[1]):
                best = (k, value)
        return self._make_extreme(kind, best[0])

    # -- reducer --
    def advance(self, bar: Bar) -> List[Dict[str, Any]]:
        if not bar.final:
            raise ValueError("advance() accepts completed bars only; use preview() for a forming bar.")
        st = self.state
        j = len(st.bars)
        if bar.index != j:
            raise ValueError(f"Bars must be contiguous: expected index {j}, got {bar.index}.")
        record = {
            "h": to_ticks_lenient(bar.high, self.tick), "l": to_ticks_lenient(bar.low, self.tick),
            "c": to_ticks_lenient(bar.close, self.tick), "t": bar.time,
            "a": bar.available_at if bar.available_at is not None else bar.time,
        }
        st.bars.append(record)
        atr_price = self._atr.update(bar.high, bar.low, bar.close)
        if atr_price is not None:
            st.atr_by_index[j] = atr_price / self.tick
            st.atr_history.append(atr_price / self.tick)

        def time_of(index: int, available: bool = False):
            row = st.bars[index]
            return row["a"] if available else row["t"]

        events: List[Dict[str, Any]] = []

        if st.mode == "WARMUP":
            # Need ATR_(j-1) to freeze a threshold for an extreme at j.
            if (j - 1) in st.atr_by_index or self.cfg.atr_multiplier <= 0:
                st.mode = "INIT"
                st.init_start = j
            else:
                return events

        if st.mode == "INIT":
            return self._advance_init(j, record, time_of, events)
        return self._advance_track(j, record, time_of, events)

    def _advance_init(self, j, record, time_of, events):
        st = self.state
        updated_high = updated_low = False
        if st.run_high is None or record["h"] > st.run_high.price:
            st.run_high = self._make_extreme("HIGH", j)
            updated_high = True
        if st.run_low is None or record["l"] < st.run_low.price:
            st.run_low = self._make_extreme("LOW", j)
            updated_low = True
        high_q = (not updated_high and j > st.run_high.index and st.run_high.threshold is not None
                  and st.run_high.price - record["c"] >= st.run_high.threshold
                  and self._fractal_ok(st.run_high, j))
        low_q = (not updated_low and j > st.run_low.index and st.run_low.threshold is not None
                 and record["c"] - st.run_low.price >= st.run_low.threshold
                 and self._fractal_ok(st.run_low, j))
        if high_q and low_q:
            st.log.append({"event": "AMBIGUOUS_FIRST_ANCHOR", "at_index": j})
            st.run_high = st.run_low = None
            st.init_start = j + 1
            return events
        if high_q:
            pivot = self._confirm(st.run_high, j, time_of)
            events.append({"type": "PIVOT_CONFIRMED", "pivot": pivot})
            st.provisional = self._opposite_after("LOW", pivot.index, j)
            st.mode = "TRACK_LOW"
        elif low_q:
            pivot = self._confirm(st.run_low, j, time_of)
            events.append({"type": "PIVOT_CONFIRMED", "pivot": pivot})
            st.provisional = self._opposite_after("HIGH", pivot.index, j)
            st.mode = "TRACK_HIGH"
        if st.mode != "INIT":
            st.run_high = st.run_low = None
            events.append({"type": "PROVISIONAL", "kind": st.provisional.kind, "index": st.provisional.index})
        return events

    def _advance_track(self, j, record, time_of, events):
        st = self.state
        prov = st.provisional
        last = st.pivots[-1]
        if prov.kind == "HIGH":
            if record["h"] > prov.price:
                st.provisional = self._make_extreme("HIGH", j)
                events.append({"type": "PROVISIONAL", "kind": "HIGH", "index": j})
                return events  # never infer the opposite turn on the updating bar
            reversed_enough = prov.threshold is not None and prov.price - record["c"] >= prov.threshold
            leg = prov.price - last.price_ticks
        else:
            if record["l"] < prov.price:
                st.provisional = self._make_extreme("LOW", j)
                events.append({"type": "PROVISIONAL", "kind": "LOW", "index": j})
                return events
            reversed_enough = prov.threshold is not None and record["c"] - prov.price >= prov.threshold
            leg = last.price_ticks - prov.price
        if (j > prov.index and reversed_enough
                and prov.index - last.index >= self.cfg.min_bars
                and leg >= self.cfg.min_leg_ticks and leg > 0
                and self._fractal_ok(prov, j)):
            pivot = self._confirm(prov, j, time_of)
            events.append({"type": "PIVOT_CONFIRMED", "pivot": pivot})
            opposite = "LOW" if prov.kind == "HIGH" else "HIGH"
            st.provisional = self._opposite_after(opposite, pivot.index, j)
            st.mode = "TRACK_LOW" if opposite == "LOW" else "TRACK_HIGH"
        return events

    # -- preview (disposable) --
    def preview(self, forming: Bar) -> Dict[str, Any]:
        """Dotted overlay from a forming bar or tick; never changes state."""
        st = self.state
        out: Dict[str, Any] = {"kind": "PREVIEW", "scale": self.cfg.scale, "provisional": None, "warning": None}
        prov = st.provisional
        if prov is None:
            return out
        high = to_ticks_lenient(forming.high, self.tick)
        low = to_ticks_lenient(forming.low, self.tick)
        close = to_ticks_lenient(forming.close, self.tick)
        price = prov.price
        index = prov.index
        if prov.kind == "HIGH" and high > prov.price:
            price, index = high, forming.index
        elif prov.kind == "LOW" and low < prov.price:
            price, index = low, forming.index
        out["provisional"] = {"kind": prov.kind, "index": index, "price": price * self.tick,
                              "price_ticks": price, "status": "PROVISIONAL"}
        if prov.threshold is not None and index == prov.index:
            distance = (prov.price - close) if prov.kind == "HIGH" else (close - prov.price)
            if distance >= prov.threshold:
                out["warning"] = "Forming bar would reverse the provisional extreme; not confirmed until the bar closes."
        return out


# ---------------------------------------------------------------- fractal

class FractalDetector:
    """Standalone fractal observations (strict left, weak right)."""

    def __init__(self, stream_id: str, tick: float, left: int = 2, right: int = 2, scale: str = "F"):
        if left < 1 or right < 1:
            raise ValueError("Fractal L and R must be >= 1.")
        self.stream_id, self.tick, self.left, self.right, self.scale = stream_id, float(tick), left, right, scale
        self.bars: List[Dict[str, int]] = []
        self.observations: List[Pivot] = []
        self.log: List[Dict[str, Any]] = []

    def advance(self, bar: Bar) -> List[Pivot]:
        if not bar.final:
            raise ValueError("advance() accepts completed bars only.")
        j = len(self.bars)
        if bar.index != j:
            raise ValueError(f"Bars must be contiguous: expected index {j}, got {bar.index}.")
        self.bars.append({"h": to_ticks_lenient(bar.high, self.tick), "l": to_ticks_lenient(bar.low, self.tick),
                          "t": bar.time, "a": bar.available_at if bar.available_at is not None else bar.time})
        i = j - self.right  # evaluated only once bar i+R is final
        if i - self.left < 0:
            return []
        b = self.bars
        is_high = all(b[i]["h"] > b[k]["h"] for k in range(i - self.left, i)) and \
            all(b[i]["h"] >= b[k]["h"] for k in range(i + 1, j + 1))
        is_low = all(b[i]["l"] < b[k]["l"] for k in range(i - self.left, i)) and \
            all(b[i]["l"] <= b[k]["l"] for k in range(i + 1, j + 1))
        if is_high and is_low:
            self.log.append({"event": "SIMULTANEOUS_HIGH_LOW_REJECTED", "index": i})
            return []
        found = []
        for kind, flag in (("HIGH", is_high), ("LOW", is_low)):
            if flag:
                pivot = Pivot(id=f"{self.stream_id}:{self.scale}:FRACTAL:{kind}:{i}", kind=PivotKind(kind), index=i,
                              price_ticks=b[i]["h"] if kind == "HIGH" else b[i]["l"], known_at_index=j,
                              status=PivotStatus.CONFIRMED, scale=self.scale, method="FRACTAL",
                              time=b[i]["t"], confirmed_time=b[j]["a"])
                self.observations.append(pivot)
                found.append(pivot)
        return found


def fractal_chain(observations: Sequence[Pivot], min_leg_ticks: int = 0, min_bars: int = 0) -> Dict[str, Any]:
    """
    Alternating chain from immutable fractal observations. The first opposite
    qualified observation extends the chain; a later more extreme same-side
    observation marks the chain stale and forks a new chain from it.
    """
    chains: List[Dict[str, Any]] = []
    current: List[Pivot] = []
    for obs in sorted(observations, key=lambda p: (p.known_at_index, p.index)):
        if not current:
            current = [obs]
            continue
        last = current[-1]
        if obs.kind == last.kind:
            more_extreme = obs.price_ticks > last.price_ticks if obs.kind == PivotKind.HIGH \
                else obs.price_ticks < last.price_ticks
            if more_extreme:
                chains.append({"pivots": current, "stale": True, "stale_by": obs.id})
                current = [obs]
            continue  # suppress later same-side duplicates
        if abs(obs.price_ticks - last.price_ticks) >= min_leg_ticks and obs.index - last.index >= min_bars:
            current.append(obs)
    if current:
        chains.append({"pivots": current, "stale": False, "stale_by": None})
    return {"chains": chains, "active": chains[-1]["pivots"] if chains else []}


def run_detector(cfg: DetectorConfig, bars: Sequence[Bar], stream_id: str, tick: float,
                 point: Optional[float] = None) -> ReversalDetector:
    detector = ReversalDetector(cfg, stream_id, tick, point)
    for bar in bars:
        if bar.final:
            detector.advance(bar)
    return detector
