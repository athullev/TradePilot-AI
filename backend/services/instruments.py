"""
Instrument specifications.

Futures and CFD specifications are kept completely separate:

- FUTURES_SPECS hold exchange contract facts for NQ and YM futures.
- CFD specifications are never hard-coded. They are read from the broker
  through MT5 symbol_info() (read-only), validated, and stored per broker
  symbol in ``cfd_spec_registry``. A missing or invalid value makes the
  spec "unknown"; nothing is guessed and no default (such as 1.0) is
  substituted. Calculations that need a tick size must refuse to run
  while it is unknown.

Analysis parameters (regime buffer, TPO row size) are tunable judgement
values, not market facts, and are also kept separate for futures and CFDs.
"""

import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from math import isfinite
from typing import Optional


# --------------------------------------------------
# FUTURES (exchange contract facts)
# --------------------------------------------------

@dataclass(frozen=True)
class FuturesSpec:
    symbol: str
    description: str
    exchange: str
    tick_size: float
    session_rule: str


FUTURES_SPECS = {
    "NQ": FuturesSpec(
        symbol="NQ",
        description="E-mini Nasdaq-100 futures",
        exchange="CME",
        tick_size=0.25,
        session_rule="cme_equity_index",
    ),
    "YM": FuturesSpec(
        symbol="YM",
        description="E-mini Dow Jones ($5) futures",
        exchange="CBOT",
        tick_size=1.0,
        session_rule="cme_equity_index",
    ),
}


# --------------------------------------------------
# CFDs (broker symbols; specs come from MT5 only)
# --------------------------------------------------

# Broker symbol -> canonical symbol used in stored market events.
CFD_BROKER_SYMBOLS = {
    "USTEC": "NASDAQ_CFD",
    "USTECH100M": "NASDAQ_CFD",
    "US30": "US30_CFD",
    "US30M": "US30_CFD",
}

CFD_CANONICAL_SYMBOLS = frozenset(CFD_BROKER_SYMBOLS.values())

# MetaTrader5 SYMBOL_TRADE_MODE_* values.
TRADE_MODE_NAMES = {
    0: "disabled",
    1: "long_only",
    2: "short_only",
    3: "close_only",
    4: "full",
}


@dataclass(frozen=True)
class CfdSpec:
    broker_symbol: str
    canonical_symbol: str
    status: str                      # "known" or "unknown"
    tick_size: Optional[float] = None
    point: Optional[float] = None
    digits: Optional[int] = None
    trade_mode: Optional[int] = None
    trade_mode_name: Optional[str] = None
    reason: Optional[str] = None
    read_at: Optional[str] = None
    source: str = "mt5.symbol_info"

    @property
    def is_known(self) -> bool:
        return self.status == "known"

    def to_dict(self) -> dict:
        return asdict(self)


def canonical_cfd_symbol(broker_symbol: str) -> str:
    if not isinstance(broker_symbol, str):
        raise ValueError("Broker symbol must be a string.")

    symbol = broker_symbol.strip().upper()

    if symbol not in CFD_BROKER_SYMBOLS:
        supported = ", ".join(sorted(CFD_BROKER_SYMBOLS))
        raise ValueError(
            f"Unsupported broker symbol: {symbol}. "
            f"Supported broker symbols: {supported}."
        )

    return CFD_BROKER_SYMBOLS[symbol]


def _positive_finite(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and value > 0
    )


def _decimal(value) -> Decimal:
    return Decimal(repr(float(value)))


def unknown_cfd_spec(broker_symbol: str, reason: str, read_at=None) -> CfdSpec:
    return CfdSpec(
        broker_symbol=broker_symbol,
        canonical_symbol=CFD_BROKER_SYMBOLS.get(broker_symbol, "unknown"),
        status="unknown",
        reason=reason,
        read_at=read_at,
    )


def validate_cfd_symbol_info(
    broker_symbol: str,
    info,
    read_at: Optional[datetime] = None,
) -> CfdSpec:
    """
    Build a CFD spec from an MT5 symbol_info() result.

    Returns status "known" only if tick size, point and digits are all
    present, finite, positive and mutually consistent. Otherwise returns
    status "unknown" with the reason.
    """

    canonical = canonical_cfd_symbol(broker_symbol)
    broker_symbol = broker_symbol.strip().upper()
    read_at_text = (read_at or datetime.now(timezone.utc)).isoformat()

    def unknown(reason):
        return unknown_cfd_spec(broker_symbol, reason, read_at_text)

    if info is None:
        return unknown("MT5 symbol_info() returned no data.")

    tick_size = getattr(info, "trade_tick_size", None)
    point = getattr(info, "point", None)
    digits = getattr(info, "digits", None)
    trade_mode = getattr(info, "trade_mode", None)

    if not _positive_finite(tick_size):
        return unknown("trade_tick_size is missing or not a positive number.")

    if not _positive_finite(point):
        return unknown("point is missing or not a positive number.")

    if (
        not isinstance(digits, int)
        or isinstance(digits, bool)
        or not 0 <= digits <= 10
    ):
        return unknown("digits is missing or invalid.")

    try:
        point_decimal = _decimal(point)
        tick_decimal = _decimal(tick_size)
    except (InvalidOperation, ValueError):
        return unknown("point or trade_tick_size cannot be represented.")

    expected_point = Decimal(1).scaleb(-digits)

    if point_decimal != expected_point:
        return unknown(
            f"point ({point}) does not match digits ({digits})."
        )

    ratio = tick_decimal / point_decimal

    if ratio != ratio.to_integral_value() or ratio < 1:
        return unknown(
            f"trade_tick_size ({tick_size}) is not a whole multiple "
            f"of point ({point})."
        )

    if (
        isinstance(trade_mode, int)
        and not isinstance(trade_mode, bool)
        and trade_mode in TRADE_MODE_NAMES
    ):
        mode, mode_name = trade_mode, TRADE_MODE_NAMES[trade_mode]
    else:
        mode, mode_name = None, None

    return CfdSpec(
        broker_symbol=broker_symbol,
        canonical_symbol=canonical,
        status="known",
        tick_size=float(tick_size),
        point=float(point),
        digits=digits,
        trade_mode=mode,
        trade_mode_name=mode_name,
        reason=None,
        read_at=read_at_text,
    )


class CfdSpecRegistry:
    """Thread-safe store of the latest validated CFD spec per broker symbol."""

    def __init__(self):
        self._specs = {}
        self._lock = threading.Lock()

    def update(self, spec: CfdSpec) -> None:
        if not isinstance(spec, CfdSpec):
            raise ValueError("A CfdSpec is required.")

        with self._lock:
            self._specs[spec.broker_symbol] = spec

    def get(self, broker_symbol: str) -> CfdSpec:
        symbol = broker_symbol.strip().upper()
        canonical_cfd_symbol(symbol)  # validates the symbol

        with self._lock:
            spec = self._specs.get(symbol)

        if spec is None:
            return unknown_cfd_spec(
                symbol,
                "Not read from MT5 yet (MT5 has not been reachable "
                "since the backend started, or this symbol is not polled).",
            )

        return spec

    def snapshot(self) -> dict:
        return {
            symbol: self.get(symbol).to_dict()
            for symbol in sorted(CFD_BROKER_SYMBOLS)
        }

    def clear(self) -> None:
        with self._lock:
            self._specs.clear()


cfd_spec_registry = CfdSpecRegistry()


# --------------------------------------------------
# ANALYSIS PARAMETERS (tunable, not market facts)
# --------------------------------------------------

@dataclass(frozen=True)
class AnalysisParameters:
    # Distance beyond VAH/VAL, in price points, still called "transition".
    regime_buffer_points: float
    # Price height of one TPO row, in price points.
    tpo_row_size_points: float


FUTURES_ANALYSIS_PARAMETERS = {
    "NQ": AnalysisParameters(regime_buffer_points=10.0, tpo_row_size_points=5.0),
    "YM": AnalysisParameters(regime_buffer_points=30.0, tpo_row_size_points=10.0),
}

CFD_ANALYSIS_PARAMETERS = {
    "USTEC": AnalysisParameters(regime_buffer_points=10.0, tpo_row_size_points=5.0),
    "USTECH100M": AnalysisParameters(regime_buffer_points=10.0, tpo_row_size_points=5.0),
    "US30": AnalysisParameters(regime_buffer_points=30.0, tpo_row_size_points=10.0),
    "US30M": AnalysisParameters(regime_buffer_points=30.0, tpo_row_size_points=10.0),
}


def futures_spec(symbol: str) -> FuturesSpec:
    if symbol not in FUTURES_SPECS:
        raise ValueError(f"No futures specification for {symbol}.")
    return FUTURES_SPECS[symbol]
