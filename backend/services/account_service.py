"""
MT5 account and terminal state, with demo verification.

Demo classification uses MT5's own ``account_info().trade_mode``
(0 = demo, 1 = contest, 2 = real). Only ``demo`` is accepted for
DEMO_AUTO. The server name is reported as corroborating evidence but never
overrides trade_mode.

Account identity (login + server) is locked the first time an account is
seen in this backend process. If a different account appears later, the
identity is reported as changed and execution is blocked until the backend
is restarted; the platform never adopts a new identity on its own.

The login number is never returned in full or logged: only a masked form
and a salted hash are kept.
"""

import hashlib
import os
import threading
from datetime import datetime, timezone
from typing import Optional

from services.mt5_gateway import (
    ACCOUNT_MARGIN_MODE,
    ACCOUNT_TRADE_MODE,
    MT5Gateway,
    as_dict,
    gateway as default_gateway,
)


_SALT = os.urandom(16)


def mask_login(login) -> str:
    text = str(login)
    if len(text) <= 4:
        return "*" * len(text)
    return text[:2] + "*" * (len(text) - 4) + text[-2:]


def login_hash(login, server) -> str:
    return hashlib.sha256(_SALT + f"{login}|{server}".encode()).hexdigest()[:16]


class AccountService:
    def __init__(self, gateway: MT5Gateway = default_gateway):
        self.gateway = gateway
        self._lock = threading.Lock()
        self._locked_identity: Optional[dict] = None
        self._last_snapshot: Optional[dict] = None

    def reset_identity_lock(self) -> None:
        """Tests only: forget the locked identity."""
        with self._lock:
            self._locked_identity = None
            self._last_snapshot = None

    @property
    def last_snapshot(self) -> Optional[dict]:
        return self._last_snapshot

    def read(self) -> dict:
        """Fresh account + terminal snapshot. Never raises for MT5 problems."""
        checked_at = datetime.now(timezone.utc).isoformat()

        if not self.gateway.ensure_connected():
            snapshot = {
                "status": "disconnected",
                "connected": False,
                "message": self.gateway.last_error or "MT5 terminal is not connected.",
                "checked_at": checked_at,
                "verification": self._verification(None, None),
            }
            self._last_snapshot = snapshot
            return snapshot

        account = as_dict(self.gateway.call("account_info"))
        terminal = as_dict(self.gateway.call("terminal_info"))

        if not account:
            snapshot = {
                "status": "no_account",
                "connected": bool(terminal.get("connected")),
                "message": "The terminal is not logged in to a trading account.",
                "checked_at": checked_at,
                "verification": self._verification(None, terminal),
            }
            self._last_snapshot = snapshot
            return snapshot

        balance = float(account.get("balance", 0.0))
        equity = float(account.get("equity", 0.0))
        trade_mode = account.get("trade_mode")

        snapshot = {
            "status": "connected",
            "connected": bool(terminal.get("connected")),
            "checked_at": checked_at,
            "login_masked": mask_login(account.get("login")),
            "server": account.get("server"),
            "company": account.get("company"),
            "currency": account.get("currency"),
            "leverage": account.get("leverage"),
            "account_type": ACCOUNT_TRADE_MODE.get(trade_mode, "unknown"),
            "margin_mode": ACCOUNT_MARGIN_MODE.get(account.get("margin_mode"), "unknown"),
            "balance": balance,
            "equity": equity,
            "floating_profit": float(account.get("profit", equity - balance)),
            "margin": float(account.get("margin", 0.0)),
            "margin_free": float(account.get("margin_free", 0.0)),
            "margin_level": (
                float(account["margin_level"])
                if account.get("margin") and account.get("margin_level") is not None
                else None
            ),
            "trading_permissions": {
                "account_trade_allowed": bool(account.get("trade_allowed")),
                "account_expert_trading_allowed": bool(account.get("trade_expert")),
                "terminal_algo_trading_enabled": bool(terminal.get("trade_allowed")),
                "terminal_trade_api_disabled": bool(terminal.get("tradeapi_disabled")),
            },
            "terminal": {
                "build": terminal.get("build"),
                "ping_ms": (
                    round(terminal["ping_last"] / 1000, 1)
                    if terminal.get("ping_last") is not None else None
                ),
                "company": terminal.get("company"),
            },
        }
        snapshot["verification"] = self._verification(account, terminal)
        self._last_snapshot = snapshot
        return snapshot

    def _verification(self, account: Optional[dict], terminal: Optional[dict]) -> dict:
        if not account:
            return {
                "verified_demo": False,
                "identity": "unknown",
                "reasons": ["No account information from MT5."],
                "evidence": [],
            }

        login = account.get("login")
        server = str(account.get("server") or "")
        trade_mode = account.get("trade_mode")
        identity = {"hash": login_hash(login, server), "server": server}

        with self._lock:
            if self._locked_identity is None:
                self._locked_identity = identity
            identity_changed = self._locked_identity["hash"] != identity["hash"]

        evidence = [f"account_info().trade_mode = {trade_mode} ({ACCOUNT_TRADE_MODE.get(trade_mode, 'unknown')})"]
        if "demo" in server.lower():
            evidence.append(f"server name '{server}' contains 'demo'")

        reasons = []
        if trade_mode != 0:
            reasons.append(
                "Account is not a demo account according to MT5 trade_mode."
            )
        if identity_changed:
            reasons.append(
                "The MT5 account changed since the backend started "
                f"(locked server: {self._locked_identity['server']}). "
                "Restart the backend to accept a different account."
            )

        return {
            "verified_demo": trade_mode == 0 and not identity_changed,
            "identity": "changed" if identity_changed else "locked",
            "locked_server": self._locked_identity["server"],
            "reasons": reasons,
            "evidence": evidence,
        }

    def locked_identity_hash(self) -> Optional[str]:
        return None if self._locked_identity is None else self._locked_identity["hash"]


account_service = AccountService()
