"""
Request models for API endpoints that previously accepted any JSON object.

Known fields are type-checked. Unknown extra fields are still accepted
(analyzer output contains many informational keys) but they are never
used to create persistent records.
"""

from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from schemas.market_data import MarketSymbol, MarketType


PositiveFinite = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegativeFinite = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class RiskParameters(BaseModel):
    """Trade plan used for risk validation and position sizing."""

    model_config = ConfigDict(extra="forbid")

    side: Literal["long", "short"]
    entry_price: PositiveFinite
    stop_loss: PositiveFinite
    take_profit: PositiveFinite

    risk_percent: Optional[
        Annotated[float, Field(gt=0, le=100, allow_inf_nan=False)]
    ] = None

    account_balance: Optional[PositiveFinite] = None
    point_value: Optional[PositiveFinite] = None
    quantity_step: Optional[PositiveFinite] = None
    min_quantity: Optional[NonNegativeFinite] = None
    max_quantity: Optional[PositiveFinite] = None


class StrategyEvaluationRequest(BaseModel):
    """
    An order-flow analysis to evaluate (dry run: no alerts are saved).

    Mirrors the dict produced by OrderFlowAnalyzer.process_trade.
    """

    model_config = ConfigDict(extra="allow", use_enum_values=True)

    symbol: Optional[MarketSymbol] = None
    market_type: Optional[MarketType] = None
    current_price: Optional[PositiveFinite] = None

    volume_profile: Optional[dict[str, Any]] = None
    cvd: Optional[dict[str, Any]] = None
    footprint: Optional[dict[str, Any]] = None
    absorption: Optional[dict[str, Any]] = None
    tape_speed: Optional[dict[str, Any]] = None
    big_order: Optional[dict[str, Any]] = None
    bar_divergence_result: Optional[dict[str, Any]] = None
    session_reference: Optional[dict[str, Any]] = None
    breakout_acceptance: Optional[dict[str, Any]] = None

    risk_parameters: Optional[RiskParameters] = None

    event_id: Optional[Union[int, str]] = None
    source_event_id: Optional[Union[int, str]] = None
    timestamp: Optional[str] = None
    processed_trade_count: Optional[Annotated[int, Field(ge=0)]] = None

    def to_analysis(self) -> dict:
        """Plain dict for StrategyIntegration (unset fields omitted)."""
        return self.model_dump(exclude_none=True)


class StrategyScoreRequest(BaseModel):
    """A strategy evaluation result to score."""

    model_config = ConfigDict(extra="allow")

    status: str
    confirmations: Optional[dict[str, Any]] = None
    strategies: Optional[dict[str, Any]] = None
    risk_validation: Optional[dict[str, Any]] = None

    def to_evaluation(self) -> dict:
        return self.model_dump(exclude_none=True)
