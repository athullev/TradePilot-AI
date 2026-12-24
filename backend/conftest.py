"""
Pytest collection guard for the backend folder.

The ``test_mt5_*.py`` files and ``diagnose_mt5_ticks.py`` in this folder
are manual diagnostic scripts, not unit tests. Several of them connect to
the live MetaTrader 5 terminal at import time, so pytest must never
collect (import) them. Run them directly with ``python <script>`` instead.

The automated test suite lives in the top-level ``tests`` folder.
"""

collect_ignore_glob = [
    "test_mt5_*.py",
    "diagnose_mt5_ticks.py",
]
