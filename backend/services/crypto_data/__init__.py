"""
Multi-crypto market-data engine (Crypto Expansion, Slice 2).

Reads the crypto instrument registry (Slice 1), collects completed candles (M1, M5, M15, M30, H1, H4,
D1) and quotes per instrument through a ``MarketDataSource``, validates them, stores them in its own
database keyed by instrument ID, and keeps a per-stream and per-instrument health model. Read-only:
no symbol selection, no account access, no order code.
"""
