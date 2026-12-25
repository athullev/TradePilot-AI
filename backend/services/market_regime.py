
from math import isfinite


class MarketRegimeClassifier:
    """
    Classifies market conditions using price and Volume Profile value area.

    Regimes:
    - balanced: price is inside the value area.
    - transition: price has moved outside the value area but has not
      exceeded the configured transition buffer.
    - imbalanced: price has moved beyond the transition buffer.

    This is a basic price-location classifier. It does not independently
    confirm breakout acceptance, trend strength, or order-flow direction.
    """

    def __init__(self, transition_buffer: float = 1.0):
        if not self._is_valid_number(transition_buffer):
            raise ValueError("Transition buffer must be a valid number.")

        if transition_buffer < 0:
            raise ValueError("Transition buffer cannot be negative.")

        self.transition_buffer = float(transition_buffer)

    def classify(
        self,
        current_price: float,
        vah: float,
        val: float
    ) -> dict:
        """Classify the current market regime."""

        values = {
            "current_price": current_price,
            "vah": vah,
            "val": val
        }

        for name, value in values.items():
            if not self._is_valid_number(value):
                raise ValueError(f"{name} must be a valid number.")

            if value <= 0:
                raise ValueError(f"{name} must be greater than zero.")

        if vah <= val:
            raise ValueError("VAH must be greater than VAL.")

        if val <= current_price <= vah:
            return self._build_result(
                regime="balanced",
                direction="neutral",
                current_price=current_price,
                vah=vah,
                val=val,
                message="Price is trading inside the value area."
            )

        if current_price > vah:
            distance = current_price - vah

            if distance <= self.transition_buffer:
                return self._build_result(
                    regime="transition",
                    direction="bullish",
                    current_price=current_price,
                    vah=vah,
                    val=val,
                    message=(
                        "Price is above VAH but has not exceeded "
                        "the transition buffer."
                    )
                )

            return self._build_result(
                regime="imbalanced",
                direction="bullish",
                current_price=current_price,
                vah=vah,
                val=val,
                message="Price has moved above VAH beyond the buffer."
            )

        distance = val - current_price

        if distance <= self.transition_buffer:
            return self._build_result(
                regime="transition",
                direction="bearish",
                current_price=current_price,
                vah=vah,
                val=val,
                message=(
                    "Price is below VAL but has not exceeded "
                    "the transition buffer."
                )
            )

        return self._build_result(
            regime="imbalanced",
            direction="bearish",
            current_price=current_price,
            vah=vah,
            val=val,
            message="Price has moved below VAL beyond the buffer."
        )

    def _build_result(
        self,
        regime: str,
        direction: str,
        current_price: float,
        vah: float,
        val: float,
        message: str
    ) -> dict:
        return {
            "regime": regime,
            "direction": direction,
            "current_price": float(current_price),
            "vah": float(vah),
            "val": float(val),
            "transition_buffer": self.transition_buffer,
            "message": message
        }

    @staticmethod
    def _is_valid_number(value) -> bool:
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
        )
