"""
Elliott Wave Intelligence (analysis only).

An isolated domain inside TradePilot AI. It reads broker market data through
a read-only port, detects causal swings, validates the Classic and Modern
pattern catalogs of ``Elliot Wave Theory.pdf`` (SHA-256 50d1af48...b92),
ranks evidence, projects scenario trajectories and raises alerts.

It never places, checks or reads orders or positions. See
``docs/elliott-wave/`` for the design record and operator notes.

The numerical core (types, numeric, market_structure, patterns, counting,
fibonacci, channeling, ranking, multi_timeframe, trajectory, signals,
backtesting) is pure Python and imports no terminal, database or web module.
"""

ENGINE_VERSION = "1.0.0"
MODE = "ANALYSIS_ONLY"
SOURCE_PDF_SHA256 = "50d1af48425f02a64f007a870fb719d584b7ded4930d7d6aff6f966f55531b92"
