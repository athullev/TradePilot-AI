"""
In-memory fake MetaTrader 5 terminal for platform tests.

Times are produced in a broker SERVER clock (UTC + SERVER_OFFSET_HOURS),
exactly like the real terminal. Orders are simulated in memory only.
"""

import time
from collections import namedtuple
from datetime import datetime, timezone

SERVER_OFFSET_HOURS = 2

Account = namedtuple("Account", "login trade_mode server company currency leverage balance equity profit margin "
                     "margin_free margin_level trade_allowed trade_expert margin_mode")
Terminal = namedtuple("Terminal", "connected trade_allowed tradeapi_disabled build ping_last company")
Symbol = namedtuple("Symbol", "name description path trade_mode trade_calc_mode digits point trade_tick_size "
                    "trade_tick_value trade_tick_value_loss trade_tick_value_profit trade_contract_size volume_min "
                    "volume_max volume_step trade_stops_level trade_freeze_level filling_mode trade_exemode spread "
                    "spread_float currency_profit currency_margin exchange visible")
Tick = namedtuple("Tick", "time bid ask last volume time_msc flags volume_real")
Position = namedtuple("Position", "ticket identifier symbol type volume price_open price_current sl tp profit swap "
                      "magic comment time_msc")
Deal = namedtuple("Deal", "ticket order position_id symbol type entry reason volume price profit commission swap fee "
                  "magic comment time_msc")
Result = namedtuple("Result", "retcode order deal price volume comment")
CheckResult = namedtuple("CheckResult", "retcode comment margin")


def server_msc(utc_seconds=None):
    utc_seconds = time.time() if utc_seconds is None else utc_seconds
    return int((utc_seconds + SERVER_OFFSET_HOURS * 3600) * 1000)


def make_symbol(name, path="Forex\\" , trade_mode=4, digits=5, point=0.00001, tick_size=0.00001, tick_value=1.0,
                volume_min=0.01, volume_max=100.0, volume_step=0.01, stops_level=0, filling=1, calc=0, description=""):
    return Symbol(name, description or name, path + name, trade_mode, calc, digits, point, tick_size, tick_value,
                  tick_value, tick_value, 100000.0, volume_min, volume_max, volume_step, stops_level, 0, filling, 2,
                  10, True, "USD", "EUR", "", False)


class FakeMT5:
    def __init__(self):
        self.connected = True
        self.account = Account(12345678, 0, "MetaQuotes-Demo", "MetaQuotes Ltd.", "USD", 100, 100000.0, 100000.0,
                               0.0, 0.0, 100000.0, 0.0, True, True, 2)
        self.terminal = Terminal(True, True, False, 6416, 150000, "MetaQuotes Ltd.")
        self.symbols = {
            "EURUSD": make_symbol("EURUSD", description="Euro vs US Dollar"),
            "USTEC": make_symbol("USTEC", path="Indexes\\", trade_mode=0, digits=2, point=0.01, tick_size=0.01,
                                 tick_value=0.01, volume_min=0.1, volume_max=250, volume_step=0.1, calc=2,
                                 description="US Tech 100 Index"),
            "US30": make_symbol("US30", path="Indexes\\", trade_mode=0, digits=2, point=0.01, tick_size=0.01,
                                tick_value=0.01, volume_min=0.1, volume_max=250, volume_step=0.1, calc=2),
            "AAPL": make_symbol("AAPL", path="Nasdaq\\", digits=2, point=0.01, tick_size=0.01, tick_value=0.01,
                                volume_min=1, volume_max=1000, volume_step=1, calc=32, description="Apple Inc."),
        }
        self.quotes = {"EURUSD": (1.10000, 1.10010), "USTEC": (21000.0, 21001.4), "US30": (43000.0, 43001.2),
                       "AAPL": (190.00, 190.02)}
        self.tick_age = {}
        self.rates = {}
        self.trade_ticks = {}
        self.positions = []
        self.deals = []
        self.next_ticket = 1000
        self.calls = []
        self.sent = []
        self.check_retcode = 0
        self.send_retcode = 10009
        self.margin_per_lot = 1100.0

    # --- connection ---
    def initialize(self, *a, **k):
        self.calls.append("initialize")
        return self.connected

    def shutdown(self):
        return True

    def last_error(self):
        return (1, "fake error")

    def terminal_info(self):
        return self.terminal if self.connected else None

    def account_info(self):
        return self.account if self.connected else None

    # --- symbols / quotes ---
    def symbols_get(self, *a, **k):
        return tuple(self.symbols.values())

    def symbols_total(self):
        return len(self.symbols)

    def symbol_info(self, name):
        return self.symbols.get(name)

    def symbol_select(self, name, enable=True):
        self.calls.append(("symbol_select", name))
        return name in self.symbols

    def symbol_info_tick(self, name):
        if name not in self.quotes:
            return None
        bid, ask = self.quotes[name]
        msc = server_msc(time.time() - self.tick_age.get(name, 0.5))
        return Tick(msc // 1000, bid, ask, 0.0, 0, msc, 6, 0.0)

    def copy_rates_from_pos(self, symbol, timeframe, start, count):
        self.calls.append(("copy_rates_from_pos", symbol, timeframe, count))
        bars = self.rates.get((symbol, timeframe))
        if bars is None:
            return None
        return bars[-count:]

    def copy_ticks_from(self, symbol, since, count, flags):
        return self.trade_ticks.get(symbol, [])

    # --- trading ---
    def positions_get(self, *a, **k):
        return tuple(self.positions)

    def positions_total(self):
        return len(self.positions)

    def history_deals_get(self, *a, position=None, **k):
        if position is not None:
            return tuple(d for d in self.deals if d.position_id == position)
        return tuple(self.deals)

    def order_calc_margin(self, order_type, symbol, volume, price):
        return self.margin_per_lot * volume

    def order_check(self, request):
        self.calls.append(("order_check", request["symbol"]))
        return CheckResult(self.check_retcode, "Done" if self.check_retcode == 0 else "Invalid", 0.0)

    def order_send(self, request):
        self.sent.append(dict(request))
        if self.send_retcode != 10009:
            return Result(self.send_retcode, 0, 0, 0.0, 0.0, "Rejected")
        if request["action"] == 6:  # SLTP
            self.positions = [p._replace(sl=request["sl"], tp=request.get("tp", p.tp)) if p.ticket == request["position"] else p
                              for p in self.positions]
            return Result(10009, 0, 0, 0.0, 0.0, "Done")
        ticket = self.next_ticket
        self.next_ticket += 1
        position = Position(ticket, ticket, request["symbol"], request["type"], request["volume"], request["price"],
                            request["price"], request["sl"], request.get("tp", 0.0), 0.0, 0.0, request["magic"],
                            request["comment"], server_msc())
        self.positions.append(position)
        self.deals.append(Deal(ticket + 50000, ticket, ticket, request["symbol"], request["type"], 0, 3,
                               request["volume"], request["price"], 0.0, 0.0, 0.0, 0.0, request["magic"],
                               request["comment"], server_msc()))
        return Result(10009, ticket, ticket + 50000, request["price"], request["volume"], "Request executed")

    # --- helpers for tests ---
    def close_position(self, ticket, price, profit, reason):
        position = next(p for p in self.positions if p.ticket == ticket)
        self.positions = [p for p in self.positions if p.ticket != ticket]
        self.deals.append(Deal(ticket + 90000, ticket + 1, ticket, position.symbol, 1 - position.type, 1, reason,
                               position.volume, price, profit, 0.0, 0.0, 0.0, position.magic, "", server_msc()))

    def set_rates(self, symbol, timeframe, bars):
        """bars: list of (utc_seconds, open, high, low, close, tick_volume)."""
        self.rates[(symbol, timeframe)] = [
            {"time": int(t + SERVER_OFFSET_HOURS * 3600), "open": o, "high": h, "low": l, "close": c,
             "tick_volume": v, "spread": 10, "real_volume": 0}
            for (t, o, h, l, c, v) in bars
        ]
