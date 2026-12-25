"""
Operator runner of the multi-instrument crypto Elliott analysis (Slice 3). Disabled by default.

    TRADEPILOT_CRYPTO_ANALYSIS_ENABLED=1 python -m services.elliott_wave.run_crypto_analysis --once
    TRADEPILOT_CRYPTO_ANALYSIS_ENABLED=1 python -m services.elliott_wave.run_crypto_analysis --interval 60

It READS candles that the multi-crypto data engine already stored (``crypto_market_data.db``) and
WRITES analysis to the Elliott store. It never connects to MetaTrader 5, never collects market data
and never invokes the crypto data operator runner: it imports no MT5 port, gateway or data source
(enforced by tests/elliott_wave/test_read_only_boundary.py). ``--source-kind`` labels what the
stored candles are (default MT5_LIVE: candles collected by the data engine from the terminal).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from typing import List, Optional

ENABLE_ENV_VAR = "TRADEPILOT_CRYPTO_ANALYSIS_ENABLED"


def enabled() -> bool:
    return os.environ.get(ENABLE_ENV_VAR, "0").strip().lower() in ("1", "true", "yes", "on")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="TradePilot multi-instrument crypto Elliott analysis (analysis only).")
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    parser.add_argument("--interval", type=float, default=60.0, help="seconds between cycles in loop mode")
    parser.add_argument("--source-kind", default="MT5_LIVE",
                        choices=("MT5_LIVE", "MT5_HISTORICAL", "HISTORICAL_FIXTURE", "SYNTHETIC_TEST"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not enabled():
        logging.error("Refused: set %s=1 to run the crypto Elliott analysis runner.", ENABLE_ENV_VAR)
        return 2

    from .crypto_analysis import CryptoAnalysisConfig, CryptoElliottAnalyzer

    analyzer = CryptoElliottAnalyzer(config=CryptoAnalysisConfig(source_kind=args.source_kind))
    try:
        while True:
            r = analyzer.run_cycle()
            logging.info("cycle: instruments=%s streams=%s", r["instruments"], r["streams_by_status"])
            if args.once:
                break
            time.sleep(max(5.0, args.interval))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
