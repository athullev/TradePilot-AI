"""
Standalone Elliott scanner process (Phase 4).

Running the scanner in its own process keeps the API process responsive: analysis is CPU-bound
Python, and inside the API process it competes for the interpreter lock. With this runner the
API process sets ``TRADEPILOT_ELLIOTT_SCANNER=0`` (the default) and only reads the Elliott store
(WAL; lock-free reads). The SQLite lease ``lease:scanner`` guarantees a single active scanner
across processes.

    python -m services.elliott_wave.run_scanner --once          # one full pass, then exit
    python -m services.elliott_wave.run_scanner --max-batches 4 # bounded number of batches
    python -m services.elliott_wave.run_scanner                 # loop (Ctrl+C to stop)

Analysis only. MT5 access goes through the process-isolated, read-only gateway; no order,
position or account-modifying call exists on that path.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from typing import List, Optional


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="TradePilot Elliott Wave scanner (analysis only).")
    parser.add_argument("--once", action="store_true", help="run one full pass and exit")
    parser.add_argument("--max-batches", type=int, default=0, help="stop after this many batches (0 = no limit)")
    parser.add_argument("--no-discover", action="store_true", help="skip symbol discovery")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from .mt5_isolation import close_shared_gateway
    from .scanner import Scanner

    scanner = Scanner()

    def _stop(*_):
        scanner._stop.set()
    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _stop)
    try:
        if args.max_batches:
            if not args.no_discover:
                scanner.discover()
            for _ in range(args.max_batches):
                r = scanner.run_batch()
                logging.info("batch %s: processed=%s cursor=%s/%s busy=%s backoff=%s", r["run_id"], r["processed"],
                             r["cursor"], r["total"], r.get("busy"), bool(r.get("backoff")))
                if r["finished"] or r.get("busy") or r.get("backoff") or r.get("memory_limit") or scanner._stop.is_set():
                    break
        elif args.once:
            r = scanner.run_full(discover=not args.no_discover)
            logging.info("pass finished: ok=%s batches=%s", r.get("ok"), r.get("batches"))
        else:
            while not scanner._stop.is_set():
                scanner.run_full(discover=not args.no_discover)
                scanner._stop.wait(scanner.config.loop_interval_seconds)
    finally:
        close_shared_gateway()
    return 0


if __name__ == "__main__":
    sys.exit(main())
