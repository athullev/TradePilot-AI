
from services.order_flow_analyzer import OrderFlowAnalyzer


class OrderFlowManager:
    """
    Central manager for independent order-flow analyzers.

    Each symbol and market type receives its own analyzer.
    """

    def __init__(self):
        self.analyzers = {}

    def get_analyzer(self, symbol: str, market_type: str):
        symbol = symbol.upper()
        market_type = market_type.lower()

        key = (symbol, market_type)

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


order_flow_manager = OrderFlowManager()
