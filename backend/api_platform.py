"""
Trading-platform API: account, instruments, watchlist, broker candles,
AMT analysis, signals, execution, risk, positions, analytics and
notifications (REST + WebSocket).
"""

import asyncio
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from services import notification_service, risk_controls, signal_service
from services.account_service import account_service
from services.amt_service import amt_service
from services.analytics_service import analytics_service
from services.candle_service import CandleError, candle_service
from services.execution_service import MAGIC_NUMBER, execution_service
from services.instrument_service import instrument_service
from services.mt5_gateway import as_dict, gateway
from services.security import require_api_key, websocket_origin_allowed, write_protection_enabled
from services.trading_pipeline import set_strategy_enabled, strategy_switches


router = APIRouter()
WRITE = [Depends(require_api_key)]


def require_key_for_risk_changes() -> None:
    """In DEMO_AUTO, risk-loosening changes need TRADEPILOT_API_KEY configured."""
    if execution_service.mode["effective"] == "DEMO_AUTO" and not write_protection_enabled():
        raise HTTPException(
            status_code=403,
            detail="DEMO_AUTO is active: set TRADEPILOT_API_KEY before changing risk settings, "
                   "strategy switches or releasing the kill switch.",
        )


RISK_WRITE = [Depends(require_api_key), Depends(require_key_for_risk_changes)]


class WatchlistAdd(BaseModel):
    symbol: str = Field(min_length=1, max_length=64)


class FavouriteUpdate(BaseModel):
    favourite: bool


class StrategySwitch(BaseModel):
    enabled: bool


class KillSwitchRequest(BaseModel):
    active: bool
    reason: str = Field(default="Activated from the dashboard.", max_length=300)


class NotificationsRead(BaseModel):
    ids: Optional[List[int]] = None


# ---------------- account / platform ----------------

@router.get("/account")
def get_account():
    return account_service.read()


@router.get("/account/summary")
def get_account_summary():
    """Account plus daily P/L, open positions and execution mode (Overview)."""
    account = account_service.read()
    daily, open_positions = None, None
    if account.get("status") == "connected":
        try:
            daily = execution_service.daily_pnl(account)
        except Exception:
            daily = None
        positions = gateway.call("positions_get")
        open_positions = None if positions is None else len(positions)
    return {"account": account, "daily_pnl": daily, "open_positions": open_positions,
            "execution_mode": execution_service.mode}


@router.get("/platform/status")
def platform_status():
    from main import platform_runtime

    snapshot = account_service.last_snapshot or {}
    return {
        "runtime": platform_runtime.state if platform_runtime else {"running": False},
        "mt5": {"connected": snapshot.get("status") == "connected", "last_error": gateway.last_error,
                "last_success_at": gateway.last_success_at.isoformat() if gateway.last_success_at else None,
                "server_utc_offset_hours": gateway.offset_hours},
        "execution": execution_service.status(),
        "websocket_clients": notification_service.hub.client_count,
    }


# ---------------- instruments / watchlist ----------------

@router.get("/instruments")
def search_instruments(query: str = "", category: Optional[str] = None, tradable_only: bool = False,
                       limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    return instrument_service.search(query, category, tradable_only, limit, offset)


@router.get("/instruments/{symbol}")
def instrument_details(symbol: str):
    details = instrument_service.details(symbol)
    if details is None:
        raise HTTPException(status_code=404, detail=f"MT5 does not expose {symbol} (or MT5 is disconnected).")
    return details


@router.get("/watchlist")
def get_watchlist():
    return {"watchlist": instrument_service.watchlist(), "quotes": instrument_service.quotes()}


@router.post("/watchlist", dependencies=WRITE)
def add_watchlist(body: WatchlistAdd):
    try:
        return {"watchlist": instrument_service.add_to_watchlist(body.symbol)}
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    except ConnectionError as error:
        raise HTTPException(status_code=503, detail=str(error))


@router.delete("/watchlist/{symbol}", dependencies=WRITE)
def remove_watchlist(symbol: str):
    return {"watchlist": instrument_service.remove_from_watchlist(symbol)}


@router.put("/watchlist/{symbol}/favourite", dependencies=WRITE)
def favourite_watchlist(symbol: str, body: FavouriteUpdate):
    try:
        return {"watchlist": instrument_service.set_favourite(symbol, body.favourite)}
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error))


# ---------------- market data / AMT ----------------

@router.get("/candles/{symbol}")
def get_candles(symbol: str, timeframe: str = "M5", limit: int = Query(300, ge=1, le=2000)):
    try:
        return candle_service.get_candles(symbol, timeframe, limit)
    except CandleError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.get("/amt/{symbol}")
def get_amt(symbol: str):
    return amt_service.analyse(symbol)


# ---------------- signals / strategies ----------------

@router.get("/signals")
def get_signals(limit: int = Query(100, ge=1, le=500), symbol: Optional[str] = None, status: Optional[str] = None):
    return {"signals": signal_service.list_signals(limit, symbol, status), "lifecycle": signal_service.LIFECYCLE,
            "risk_template": signal_service.RISK_TEMPLATE_NOTE}


@router.get("/strategies/settings")
def get_strategy_settings():
    return {"enabled": strategy_switches()}


@router.put("/strategies/{name}", dependencies=RISK_WRITE)
def put_strategy(name: str, body: StrategySwitch):
    try:
        return {"enabled": set_strategy_enabled(name, body.enabled)}
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


# ---------------- execution / risk / positions ----------------

@router.get("/execution/status")
def get_execution_status():
    return execution_service.status()


@router.get("/execution/orders")
def get_orders(limit: int = Query(200, ge=1, le=1000)):
    return {"orders": execution_service.list_orders(limit)}


@router.post("/execution/kill-switch")
def kill_switch(body: KillSwitchRequest):
    # Activating is always allowed (safety first); releasing is protected.
    if body.active:
        return execution_service.activate_kill_switch(body.reason)
    raise HTTPException(status_code=405, detail="Use POST /execution/kill-switch/release to release it.")


@router.post("/execution/kill-switch/release", dependencies=RISK_WRITE)
def release_kill_switch(body: KillSwitchRequest):
    return execution_service.deactivate_kill_switch(body.reason)


@router.get("/risk/settings")
def get_risk_settings():
    return risk_controls.get_risk_settings()


@router.put("/risk/settings", dependencies=RISK_WRITE)
def put_risk_settings(changes: dict):
    try:
        return risk_controls.update_risk_settings(changes)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.get("/positions")
def get_positions():
    if not gateway.ensure_connected():
        raise HTTPException(status_code=503, detail="MT5 is not connected.")
    positions = []
    for raw in gateway.call("positions_get") or ():
        p = as_dict(raw)
        positions.append({
            "ticket": p.get("ticket"), "symbol": p.get("symbol"),
            "side": "buy" if p.get("type") == 0 else "sell", "volume": p.get("volume"),
            "entry_price": p.get("price_open"), "current_price": p.get("price_current"),
            "stop_loss": p.get("sl") or None, "take_profit": p.get("tp") or None,
            "floating_profit": p.get("profit"), "swap": p.get("swap"),
            "opened_at": gateway.server_msc_to_utc(p["time_msc"]).isoformat() if p.get("time_msc") else None,
            "source": "tradepilot" if p.get("magic") == MAGIC_NUMBER else "manual_or_other",
            "comment": p.get("comment"),
        })
    return {"positions": positions, "source": "MT5 positions_get (live account)"}


@router.get("/analytics")
def get_analytics(days: int = Query(365, ge=1, le=3650)):
    return analytics_service.summary(days)


# ---------------- notifications ----------------

@router.get("/notifications")
def get_notifications(limit: int = Query(100, ge=1, le=500), since_id: Optional[int] = None):
    return {"notifications": notification_service.list_notifications(limit, since_id),
            "unread": notification_service.unread_count()}


@router.post("/notifications/read", dependencies=WRITE)
def read_notifications(body: NotificationsRead):
    return {"updated": notification_service.mark_read(body.ids)}


@router.websocket("/ws/notifications")
async def notifications_socket(websocket: WebSocket, since_id: Optional[int] = None):
    if not websocket_origin_allowed(websocket.headers.get("origin")):
        await websocket.close(code=1008)   # policy violation: cross-site browser origin
        return
    await websocket.accept()
    notification_service.hub.bind_loop(asyncio.get_running_loop())
    await notification_service.hub.register(websocket)
    try:
        backlog = notification_service.list_notifications(200, since_id)
        await websocket.send_json({"type": "sync", "notifications": backlog,
                                   "unread": notification_service.unread_count()})
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        await notification_service.hub.unregister(websocket)
