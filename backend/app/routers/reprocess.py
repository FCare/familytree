import httpx
from fastapi import APIRouter, HTTPException

from app.config import settings

router = APIRouter(prefix="/api/reprocess", tags=["reprocess"])


@router.post("/trigger")
async def trigger():
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(f"{settings.trigger_url}/trigger")
            resp.raise_for_status()
            return resp.json()
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not reach immich-analyze trigger server: {e}")


@router.get("/status")
async def status():
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{settings.trigger_url}/status")
            resp.raise_for_status()
            return resp.json()
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not reach immich-analyze trigger server: {e}")
