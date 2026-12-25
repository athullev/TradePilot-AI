"""
Persistent, de-duplicated notifications pushed over WebSocket.

- ``publish`` stores a notification in trading.db (unique ``dedupe_key``:
  a repeat of the same event is ignored) and pushes it to every connected
  WebSocket client.
- Clients reconnect with ``?since_id=<last id>`` and receive everything
  they missed (resynchronisation).
- Safe to call from any thread: pushes are handed to the event loop.
"""

import asyncio
import json
import logging
import sqlite3
import threading
from typing import Optional

from services import trading_store


logger = logging.getLogger(__name__)

KINDS = {
    "signal_detected", "signal_confirmed", "risk_validated", "risk_rejected",
    "order_submitted", "order_filled", "order_rejected", "stop_loss_hit",
    "take_profit_hit", "position_closed", "manual_close_detected",
    "mt5_disconnected", "mt5_reconnected", "market_data_stale",
    "risk_limit_reached", "execution_stopped", "kill_switch",
    "account_warning", "protective_stop_missing", "system",
    "elliott_wave",  # Elliott Wave analysis alerts (analysis only; never an order event)
}
SEVERITIES = ("info", "success", "warning", "critical")


class NotificationHub:
    def __init__(self):
        self._clients = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def register(self, websocket) -> None:
        with self._lock:
            self._clients.add(websocket)

    async def unregister(self, websocket) -> None:
        with self._lock:
            self._clients.discard(websocket)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def push(self, payload: dict) -> None:
        loop = self._loop
        if loop is None or loop.is_closed() or not self._clients:
            return
        try:
            loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._broadcast(payload)))
        except RuntimeError:
            pass

    async def _broadcast(self, payload: dict) -> None:
        message = json.dumps({"type": "notification", "notification": payload})
        with self._lock:
            clients = list(self._clients)
        for websocket in clients:
            try:
                await websocket.send_text(message)
            except Exception:
                await self.unregister(websocket)


hub = NotificationHub()


def publish(kind: str, title: str, message: str, *, severity: str = "info",
            dedupe_key: Optional[str] = None, data: Optional[dict] = None) -> Optional[dict]:
    """Store and push. Returns the notification, or None if it was a duplicate."""
    if kind not in KINDS:
        raise ValueError(f"Unknown notification kind {kind!r}.")
    if severity not in SEVERITIES:
        raise ValueError(f"Unknown severity {severity!r}.")

    created_at = trading_store.utc_now()
    key = dedupe_key or f"{kind}:{title}:{created_at}"
    try:
        with trading_store.connect() as db:
            cursor = db.execute(
                "INSERT INTO notifications(dedupe_key, kind, severity, title, message, data, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (key, kind, severity, title, message, json.dumps(data or {}), created_at),
            )
            notification_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        return None

    payload = {
        "id": notification_id, "kind": kind, "severity": severity, "title": title,
        "message": message, "data": data or {}, "created_at": created_at, "read": False,
    }
    logger.info("Notification %s [%s] %s", notification_id, kind, title)
    hub.push(payload)
    return payload


def list_notifications(limit: int = 100, since_id: Optional[int] = None) -> list:
    with trading_store.connect() as db:
        if since_id is not None:
            rows = db.execute(
                "SELECT * FROM notifications WHERE id > ? ORDER BY id ASC LIMIT ?", (since_id, limit)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM (SELECT * FROM notifications ORDER BY id DESC LIMIT ?) ORDER BY id ASC", (limit,)
            ).fetchall()
    return [trading_store.row_to_dict(r, ("data",)) | {"read": bool(r["read"])} for r in rows]


def mark_read(ids=None) -> int:
    with trading_store.connect() as db:
        if ids:
            placeholders = ",".join("?" for _ in ids)
            return db.execute(f"UPDATE notifications SET read = 1 WHERE id IN ({placeholders})", list(ids)).rowcount
        return db.execute("UPDATE notifications SET read = 1 WHERE read = 0").rowcount


def unread_count() -> int:
    with trading_store.connect() as db:
        return db.execute("SELECT COUNT(*) FROM notifications WHERE read = 0").fetchone()[0]
