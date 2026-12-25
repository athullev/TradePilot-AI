"""
Crypto instrument registry API (read-only data, analysis and paper flags), mounted at
/api/v1/crypto/instruments.

Reads are open like the rest of the platform API; the flag endpoint requires the API key when write
protection is enabled. The flag endpoint accepts ONLY analysis and paper: demo execution is locked
off and cannot be set here. No endpoint contacts MT5, selects a symbol, or places, checks or
modifies an order. The registry is filled by the Elliott scanner's existing discovery pass.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from services.crypto_registry import registry, store
from services.security import require_api_key

router = APIRouter(prefix="/api/v1/crypto/instruments", tags=["crypto-registry"])
WRITE = [Depends(require_api_key)]


class FlagUpdate(BaseModel):
    # Unknown fields (for example demo_execution_enabled) are rejected, not ignored.
    model_config = ConfigDict(extra="forbid")
    analysis_enabled: Optional[bool] = None
    paper_enabled: Optional[bool] = None


@router.get("")
def list_instruments(classification: Optional[str] = None, selection_status: Optional[str] = None,
                     active: Optional[bool] = None, analysis_enabled: Optional[bool] = None,
                     paper_enabled: Optional[bool] = None, asset: Optional[str] = None,
                     search: Optional[str] = None, limit: int = Query(200, ge=1, le=2000),
                     offset: int = Query(0, ge=0)):
    return registry.list_instruments(classification=classification, selection_status=selection_status,
                                     active=active, analysis_enabled=analysis_enabled, paper_enabled=paper_enabled,
                                     asset=asset, search=search, limit=limit, offset=offset)


@router.get("/summary")
def registry_summary():
    return registry.summary()


@router.get("/events")
def registry_events(kind: Optional[str] = None, limit: int = Query(200, ge=1, le=5000)):
    return {"items": store.events(kind=kind, limit=limit)}


@router.get("/{instrument_id}")
def get_instrument(instrument_id: str):
    item = registry.get_instrument(instrument_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Unknown instrument {instrument_id}.")
    return item


@router.get("/{instrument_id}/events")
def instrument_events(instrument_id: str, limit: int = Query(200, ge=1, le=5000)):
    if registry.get_instrument(instrument_id) is None:
        raise HTTPException(status_code=404, detail=f"Unknown instrument {instrument_id}.")
    return {"items": store.events(instrument_id=instrument_id, limit=limit)}


@router.put("/{instrument_id}/flags", dependencies=WRITE)
def update_flags(instrument_id: str, body: FlagUpdate):
    try:
        return registry.set_flags(instrument_id, analysis=body.analysis_enabled, paper=body.paper_enabled,
                                  actor="api")
    except registry.RegistryError as error:
        status = 404 if str(error).startswith("Unknown instrument") else 409
        raise HTTPException(status_code=status, detail=str(error))
