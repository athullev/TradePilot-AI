
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, ConfigDict


# 1. Market type
class MarketType(str, Enum):
    CFD = "cfd"
    FUTURES = "futures"


# 2. Supported instruments
class MarketSymbol(str, Enum):
    NASDAQ_CFD = "NASDAQ_CFD"
    US30_CFD = "US30_CFD"
    NQ = "NQ"
    YM = "YM"


# 3. Event type
class EventType(str, Enum):
    TRADE = "trade"
    QUOTE = "quote"


# 4. Trade direction
class AggressorSide(str, Enum):
    BUY = "buy"
    SELL = "sell"
    UNKNOWN = "unknown"


# 5. Data quality
class DataQuality(str, Enum):
    EXCHANGE = "exchange"
    BROKER = "broker"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


# 6. Supported (symbol, market type) pairs.
#    CFDs come from MT5 as quotes; futures are used for trade-level data.
SUPPORTED_INSTRUMENTS = frozenset({
    (MarketSymbol.NASDAQ_CFD.value, MarketType.CFD.value),
    (MarketSymbol.US30_CFD.value, MarketType.CFD.value),
    (MarketSymbol.NQ.value, MarketType.FUTURES.value),
    (MarketSymbol.YM.value, MarketType.FUTURES.value),
})


def validate_instrument(symbol: str, market_type: str) -> tuple[str, str]:
    """
    Return the normalised (symbol, market_type) pair or raise ValueError
    if it is not a supported instrument.
    """
    if not isinstance(symbol, str) or not isinstance(market_type, str):
        raise ValueError("Symbol and market type must be strings.")

    pair = (symbol.strip().upper(), market_type.strip().lower())

    if pair not in SUPPORTED_INSTRUMENTS:
        supported = ", ".join(
            f"{s} ({m})" for s, m in sorted(SUPPORTED_INSTRUMENTS)
        )
        raise ValueError(
            f"Unsupported instrument: {pair[0]} ({pair[1]}). "
            f"Supported instruments: {supported}."
        )

    return pair


# 7. Main market event model
class MarketEvent(BaseModel):

    model_config = ConfigDict(use_enum_values=True)

    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    symbol: MarketSymbol
    market_type: MarketType
    event_type: EventType

    # Prices and volume must be finite: Infinity and NaN are rejected.
    bid: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    ask: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    last_price: Optional[float] = Field(
        default=None, gt=0, allow_inf_nan=False
    )

    volume: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)

    aggressor_side: AggressorSide = AggressorSide.UNKNOWN

    source: str = Field(min_length=1)
    data_quality: DataQuality = DataQuality.UNKNOWN
