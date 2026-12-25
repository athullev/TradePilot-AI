"""
Fake MT5 backend that runs INSIDE the isolated worker process (spawned), SYNTHETIC.

Behaviour is chosen by keyword arguments so tests can simulate hung, slow, crashing, failing
and empty-history terminals without touching a real terminal. ``version()`` returns the call
timeline, so tests can check serialization and throttling.
"""

import os
import time

import numpy as np

RATE_DTYPE = np.dtype([("time", "<i8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"), ("close", "<f8"),
                       ("tick_volume", "<u8"), ("spread", "<i4"), ("real_volume", "<u8")])
T0 = 1_700_000_000 - (1_700_000_000 % 3600)


def _bars(n, step=3600, seed=1):
    rng = np.random.default_rng(seed)
    price, rows = 1.1, []
    for i in range(n):
        o = price
        c = o * (1 + rng.normal(0, 0.002))
        rows.append((T0 + i * step, o, max(o, c) * 1.001, min(o, c) * 0.999, c, 100, 10, 0))
        price = c
    return np.array(rows, dtype=RATE_DTYPE)


class FakeBackend:
    def __init__(self, delay=0.0, hang_on=(), crash_on=(), error_on=(), empty_on=(), visible=None,
                 hang_once_file=None, symbols=("EURUSD", "GBPUSD", "AAPL")):
        self.delay = delay
        self.hang_on = set(hang_on)
        self.crash_on = set(crash_on)
        self.error_on = set(error_on)
        self.empty_on = set(empty_on)
        self.visible = set(symbols if visible is None else visible)
        self.hang_once_file = hang_once_file
        self.symbols = list(symbols)
        self.timeline = []
        self.err = (1, "Success")

    def constants(self):
        return {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 16385, "H4": 16388, "D1": 16408, "W1": 32769,
                "MN1": 49153}

    def _symbol(self, name):
        return {"name": name, "path": "Forex\\" + name, "description": name, "digits": 5, "point": 0.00001,
                "trade_tick_size": 0.00001, "trade_calc_mode": 0, "currency_base": name[:3],
                "currency_profit": name[3:6], "visible": name in self.visible, "trade_contract_size": 100000.0}

    def call(self, name, *args):
        start = time.monotonic()
        try:
            return self._dispatch(name, *args)
        finally:
            self.timeline.append((name, start, time.monotonic()))

    def _dispatch(self, name, *args):
        sym = args[0] if args else None
        if name == "version":
            return list(self.timeline)
        if name == "last_error":
            return self.err
        if self.delay:
            time.sleep(self.delay)
        if sym in self.crash_on:
            os._exit(3)
        if sym in self.hang_on:
            time.sleep(3600)
        if self.hang_once_file and sym and os.path.exists(self.hang_once_file) and name.startswith("copy_rates"):
            with open(self.hang_once_file) as f:
                target = f.read().strip()
            if target == sym:
                os.remove(self.hang_once_file)
                time.sleep(3600)
        if sym in self.error_on:
            raise RuntimeError("simulated terminal failure")
        if name == "terminal_info":
            return {"connected": True, "build": 9999, "trade_allowed": False}
        if name == "symbols_total":
            return len(self.symbols)
        if name == "symbols_get":
            return tuple(self._symbol(s) for s in self.symbols)
        if name == "symbol_info":
            if sym not in self.symbols:
                self.err = (-4, "Not found")
                return None
            return self._symbol(sym)
        if name == "symbol_info_tick":
            if sym not in self.symbols:
                return None
            now = time.time()
            return {"time": int(now), "time_msc": int(now * 1000), "bid": 1.1, "ask": 1.1001}
        if name == "copy_rates_from_pos":
            if sym not in self.symbols:
                self.err = (-4, "Not found")
                return None
            if sym in self.empty_on:
                self.err = (1, "Success")
                return np.array([], dtype=RATE_DTYPE)
            return _bars(int(args[3]))
        raise AssertionError(f"unexpected call {name}")


def make(**kwargs):
    return FakeBackend(**kwargs)
