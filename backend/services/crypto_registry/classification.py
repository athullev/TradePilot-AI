"""
Evidence-based crypto classification of ONE broker symbol from its MT5 metadata.

Input is a metadata dict as produced by the read-only discovery (``ReadOnlyMT5Port.discover()``:
fields of ``symbol_info`` / ``symbols_get``). No symbol list is assumed and nothing is renamed.

Statuses
--------
* ``CONFIRMED``   authoritative broker metadata supports crypto: the broker's own symbol group
                  (``path``) names a crypto group, the calculation mode is a CFD mode, and nothing
                  contradicts it.
* ``PROBABLE``    only the description or the symbol name suggests crypto (hint vocabulary), with a
                  CFD calculation mode and no contradiction. Never promoted without broker evidence.
* ``CONFLICT``    broker metadata is contradictory or indicates another asset class: a FOREX
                  calculation mode, an exchange (stocks, futures, options, bonds) mode, an expiration
                  time, or a non-crypto broker group. A forex instrument is therefore never classified
                  as crypto because of its name.
* ``UNSUPPORTED`` essential contract metadata is missing or invalid.

A symbol with no crypto evidence at all (no crypto group, no hint) is not a crypto candidate and
returns ``None``.

Calculation-mode values are the documented MetaTrader5 constants, verified against the installed
package (5.0.6231): FOREX 0, FUTURES 1, CFD 2, CFDINDEX 3, CFDLEVERAGE 4, FOREX_NO_LEVERAGE 5,
EXCH_STOCKS 32, EXCH_FUTURES 33, EXCH_OPTIONS 34, EXCH_OPTIONS_MARGIN 36, EXCH_BONDS 37,
EXCH_STOCKS_MOEX 38, EXCH_BONDS_MOEX 39, SERV_COLLATERAL 64.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

CONFIRMED, PROBABLE, CONFLICT, UNSUPPORTED = "CONFIRMED", "PROBABLE", "CONFLICT", "UNSUPPORTED"
STATUSES = (CONFIRMED, PROBABLE, CONFLICT, UNSUPPORTED)

CALC_MODE_NAMES = {0: "FOREX", 1: "FUTURES", 2: "CFD", 3: "CFDINDEX", 4: "CFDLEVERAGE", 5: "FOREX_NO_LEVERAGE",
                   32: "EXCH_STOCKS", 33: "EXCH_FUTURES", 34: "EXCH_OPTIONS", 36: "EXCH_OPTIONS_MARGIN",
                   37: "EXCH_BONDS", 38: "EXCH_STOCKS_MOEX", 39: "EXCH_BONDS_MOEX", 64: "SERV_COLLATERAL"}
CFD_MODES = frozenset({2, 3, 4})
FOREX_MODES = frozenset({0, 5})
TRADE_MODE_NAMES = {0: "DISABLED", 1: "LONG_ONLY", 2: "SHORT_ONLY", 3: "CLOSE_ONLY", 4: "FULL"}

# Broker group (path segment) evidence. A crypto group is AUTHORITATIVE evidence.
CRYPTO_GROUP = re.compile(r"crypto|digital[\s_-]*(asset|currenc)", re.I)
OTHER_GROUPS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("FOREX", re.compile(r"^(forex|fx|currenc(y|ies)|majors?|minors?|exotics?|crosses)\b", re.I)),
    ("METALS", re.compile(r"metal|precious|^spot[\s_-]*(gold|silver)", re.I)),
    ("INDICES", re.compile(r"^ind(ex|ices|exes)\b", re.I)),
    ("ENERGY", re.compile(r"energ|^oil\b", re.I)),
    ("STOCKS", re.compile(r"stock|share|equit", re.I)),
    ("COMMODITIES", re.compile(r"commodit|^agri|^softs?\b", re.I)),
    ("ETFS", re.compile(r"\betfs?\b", re.I)),
    ("BONDS", re.compile(r"bond", re.I)),
    ("FUTURES", re.compile(r"future", re.I)),
)
# HINT vocabulary (description / name only). Hints alone can give at most PROBABLE; they are not a
# list of assumed instruments and never imply availability.
HINT = re.compile(r"crypto|bitcoin|ethereum|litecoin|ripple|blockchain|\bcoin\b|\btoken\b", re.I)

# Contract fields that must be present and valid for an instrument to be usable at all.
ESSENTIAL_POSITIVE = ("point", "trade_tick_size", "trade_contract_size", "volume_min", "volume_step")
ESSENTIAL_PRESENT = ("digits", "trade_calc_mode", "volume_max", "currency_profit")


def _segments(path: str) -> List[str]:
    return [s.strip() for s in re.split(r"[\\/]+", path or "") if s.strip()]


def _positive(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def contract_problems(meta: Dict[str, Any]) -> List[str]:
    problems = []
    for f in ESSENTIAL_PRESENT:
        if meta.get(f) in (None, ""):
            problems.append(f"{f} missing")
    for f in ESSENTIAL_POSITIVE:
        if not _positive(meta.get(f)):
            problems.append(f"{f} missing or not positive")
    vmin, vmax = meta.get("volume_min"), meta.get("volume_max")
    if _positive(vmin) and isinstance(vmax, (int, float)) and vmax < vmin:
        problems.append("volume_max below volume_min")
    digits = meta.get("digits")
    if digits is not None and (not isinstance(digits, int) or isinstance(digits, bool) or not 0 <= digits <= 10):
        problems.append("digits invalid")
    return problems


def classify(meta: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Classification with its evidence, or None if the symbol shows no crypto evidence at all."""
    name = str(meta.get("name") or "")
    description = str(meta.get("description") or "")
    segments = _segments(str(meta.get("path") or ""))
    evidence: List[Dict[str, Any]] = []

    crypto_groups = [s for s in segments if CRYPTO_GROUP.search(s)]
    other_groups = sorted({cls for s in segments if not CRYPTO_GROUP.search(s)
                           for cls, rx in OTHER_GROUPS if rx.search(s)})
    hints = [(field, m.group(0)) for field, text in (("name", name), ("description", description))
             for m in [HINT.search(text)] if m]
    if not crypto_groups and not hints:
        return None

    for s in crypto_groups:
        evidence.append({"kind": "BROKER_GROUP", "field": "path", "value": s, "authoritative": True,
                         "supports": "CRYPTO"})
    for field, word in hints:
        evidence.append({"kind": "HINT", "field": field, "value": word, "authoritative": False, "supports": "CRYPTO"})

    conflicts: List[str] = []
    for cls in other_groups:
        conflicts.append(f"broker group indicates {cls}")
        evidence.append({"kind": "BROKER_GROUP", "field": "path", "value": cls, "authoritative": True,
                         "supports": cls})
    calc = meta.get("trade_calc_mode")
    calc_name = CALC_MODE_NAMES.get(calc, f"UNKNOWN({calc})" if calc is not None else None)
    if calc is not None:
        if calc in CFD_MODES:
            evidence.append({"kind": "CALC_MODE", "field": "trade_calc_mode", "value": calc_name,
                             "authoritative": True, "supports": "CFD"})
        else:
            what = "FOREX" if calc in FOREX_MODES else calc_name
            conflicts.append(f"calculation mode {calc_name} indicates {what}, not a crypto CFD")
            evidence.append({"kind": "CALC_MODE", "field": "trade_calc_mode", "value": calc_name,
                             "authoritative": True, "supports": what})
    if meta.get("expiration_time"):
        conflicts.append("expiration_time present: a dated futures contract")
        evidence.append({"kind": "EXPIRATION", "field": "expiration_time", "value": meta.get("expiration_time"),
                         "authoritative": True, "supports": "FUTURES"})

    problems = contract_problems(meta)
    if conflicts:
        status, reason = CONFLICT, "; ".join(conflicts)
    elif problems:
        status, reason = UNSUPPORTED, "; ".join(problems)
    elif crypto_groups:
        status, reason = CONFIRMED, f"broker group {crypto_groups[0]!r} with calculation mode {calc_name}"
    else:
        status, reason = PROBABLE, ("crypto wording in " + ", ".join(sorted({f for f, _ in hints}))
                                    + " only; no crypto broker group")
    return {"status": status, "reason": reason, "evidence": evidence, "contract_problems": problems,
            "calc_mode": calc_name}


def assets(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Base and quote asset as reported by the broker, with provenance. Never inferred from the name."""
    base, profit = meta.get("currency_base") or None, meta.get("currency_profit") or None
    if base and base != profit:
        base_out = {"value": base, "source": "symbol_info.currency_base", "status": "BROKER_REPORTED"}
    elif base:
        base_out = {"value": None, "source": "symbol_info.currency_base", "status": "UNVERIFIED",
                    "note": f"Broker reports base currency {base!r} equal to the profit currency; "
                            "the underlying asset is not given in the metadata."}
    else:
        base_out = {"value": None, "source": None, "status": "UNVERIFIED", "note": "No base currency reported."}
    quote_out = ({"value": profit, "source": "symbol_info.currency_profit", "status": "BROKER_REPORTED"}
                 if profit else {"value": None, "source": None, "status": "UNVERIFIED"})
    return {"base": base_out, "quote": quote_out,
            "description_hint": {"value": meta.get("description") or None, "status": "UNVERIFIED_TEXT"}}
