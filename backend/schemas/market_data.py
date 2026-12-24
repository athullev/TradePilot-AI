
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


# 6. Main market event model
class MarketEvent(BaseModel):

    model_config = ConfigDict(use_enum_values=True)

    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    symbol: MarketSymbol
    market_type: MarketType
    event_type: EventType

    bid: Optional[float] = Field(default=None, gt=0)
    ask: Optional[float] = Field(default=None, gt=0)
    last_price: Optional[float] = Field(default=None, gt=0)

    volume: Optional[float] = Field(default=None, ge=0)

    aggressor_side: AggressorSide = AggressorSide.UNKNOWN

    source: str = Field(min_length=1)
    data_quality: DataQuality = DataQuality.UNKNOWN
