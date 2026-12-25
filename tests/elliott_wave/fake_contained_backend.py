"""
Fake EXACT-PATH backend that runs INSIDE a real isolated worker process (spawned), SYNTHETIC.

It accepts ``path`` like the real backend, so the worker enters its launch-containment job before
importing this module. It never imports MetaTrader5 and never contacts a terminal.
"""

import os
import sys


class Backend:
    def __init__(self, path=None, crash_on=()):
        self.path = path
        self.crash_on = set(crash_on)
        self.mt5_imported_at_init = "MetaTrader5" in sys.modules

    def constants(self):
        return {"H1": 16385}

    def call(self, name, *args):
        if name in self.crash_on:
            os._exit(7)
        if name == "version":
            return {"path": self.path, "mt5_imported": self.mt5_imported_at_init, "pid": os.getpid()}
        if name == "terminal_info":
            return {"connected": True, "trade_allowed": False}
        return None


def make(**kwargs):
    return Backend(**kwargs)
