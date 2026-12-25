"""
Operator runner of the multi-crypto data engine (NOT run during development; synthetic tests only).

    TRADEPILOT_CRYPTO_DATA_ENABLED=1 python -m services.crypto_data.run --once [--with-discovery]
    TRADEPILOT_CRYPTO_DATA_ENABLED=1 python -m services.crypto_data.run --interval 60

It refuses to start unless ``TRADEPILOT_CRYPTO_DATA_ENABLED=1``. It uses the existing read-only
``ReadOnlyMT5Port`` with symbol selection forced OFF, so every safeguard of that path applies: the
process-isolated worker, ``TRADEPILOT_ELLIOTT_MT5_PATH`` exact-path targeting, Job Object launch
containment and the one-shot connection rule. ``--with-discovery`` first runs the Elliott scanner's
single discovery pass, which also refreshes the crypto registry; without it the existing registry is
used. Running it contacts the configured terminal: operator approval is required first.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from typing import List, Optional

ENABLE_ENV_VAR = "TRADEPILOT_CRYPTO_DATA_ENABLED"


def enabled() -> bool:
    return os.environ.get(ENABLE_ENV_VAR, "0").strip().lower() in ("1", "true", "yes", "on")


def one_shot_spent(port) -> bool:
    """True when an exact-path one-shot gateway has used its only worker and that worker is gone."""
    health = port.isolation_health() if hasattr(port, "isolation_health") else None
    shot = (health or {}).get("one_shot")
    return bool(shot) and shot["attempts"] >= shot["max_worker_starts"] and not health.get("worker_pid_running")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="TradePilot multi-crypto data engine (read-only).")
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    parser.add_argument("--interval", type=float, default=60.0, help="seconds between cycles in loop mode")
    parser.add_argument("--with-discovery", action="store_true", help="run one discovery pass first")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not enabled():
        logging.error("Refused: set %s=1 to run the crypto data engine (it contacts the configured terminal).",
                      ENABLE_ENV_VAR)
        return 2

    from services.elliott_wave.mt5_isolation import close_shared_gateway
    from services.elliott_wave.mt5_port import ReadOnlyMT5Port

    from .engine import CryptoDataEngine
    from .sources import PortSource

    port = ReadOnlyMT5Port(allow_symbol_select=False)
    try:
        if args.with_discovery:
            from services.elliott_wave.scanner import Scanner

            logging.info("discovery: %s", Scanner(port=port).discover().get("crypto_registry"))
        engine = CryptoDataEngine(PortSource(port))
        while True:
            r = engine.run_cycle()
            logging.info("cycle: instruments=%s collected=%s by_status=%s", r["instruments"], r["collected"],
                         r["by_status"])
            if args.once:
                break
            if one_shot_spent(port):
                logging.error("The exact-path one-shot connection is spent; stopping. Start a new "
                              "operator-confirmed run.")
                return 3
            time.sleep(max(5.0, args.interval))
    except KeyboardInterrupt:
        pass
    finally:
        close_shared_gateway()
    return 0


if __name__ == "__main__":
    sys.exit(main())
