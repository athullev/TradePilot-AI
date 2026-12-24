
import copy
import threading

from schemas.market_data import validate_instrument
from services.order_flow_analyzer import OrderFlowAnalyzer


class OrderFlowManager:
    """
    Central manager for independent order-flow analyzers.

    Each symbol and market type receives its own analyzer.

    ``lock`` serialises access from concurrent API requests. Hold it for
    the whole of any read-modify sequence (for example a batch that may
    need to be rolled back with snapshot/restore).
    """

    def __init__(self):
        self.analyzers = {}
        self.lock = threading.RLock()

    @staticmethod
    def _key(symbol: str, market_type: str):
        # Only supported instruments may have an analyzer. This stops
        # arbitrary symbols from allocating unbounded analyzers.
        return validate_instrument(symbol, market_type)

    def get_analyzer(self, symbol: str, market_type: str):
        key = self._key(symbol, market_type)

        if key not in self.analyzers:
            self.analyzers[key] = OrderFlowAnalyzer()

        return self.analyzers[key]

    def process_trade(self, event):
        symbol = (
            event.symbol.value
            if hasattr(event.symbol, "value")
            else event.symbol
        )

        market_type = (
            event.market_type.value
            if hasattr(event.market_type, "value")
            else event.market_type
        )

        analyzer = self.get_analyzer(symbol, market_type)

        return analyzer.process_trade(event)

    def get_summary(self, symbol: str, market_type: str):
        analyzer = self.get_analyzer(symbol, market_type)

        return analyzer.get_summary()

    def reset(self, symbol: str, market_type: str):
        analyzer = self.get_analyzer(symbol, market_type)

        analyzer.reset()

    def reset_all(self):
        for analyzer in self.analyzers.values():
            analyzer.reset()

    # --------------------------------------------------
    # STAGING SUPPORT (all-or-nothing batches)
    # --------------------------------------------------

    def snapshot(self, keys) -> dict:
        """
        Deep-copy the analyzers for the given (symbol, market_type) keys.

        A key without an analyzer is recorded as None so that restore()
        removes any analyzer created afterwards.
        """
        snapshot = {}

        for symbol, market_type in keys:
            key = self._key(symbol, market_type)
            analyzer = self.analyzers.get(key)
            snapshot[key] = (
                copy.deepcopy(analyzer) if analyzer is not None else None
            )

        return snapshot

    def restore(self, snapshot: dict) -> None:
        """Put back the analyzers captured by snapshot()."""
        for key, analyzer in snapshot.items():
            if analyzer is None:
                self.analyzers.pop(key, None)
            else:
                self.analyzers[key] = analyzer


order_flow_manager = OrderFlowManager()
