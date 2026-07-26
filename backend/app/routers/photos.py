import httpx
from fastapi import APIRouter, HTTPException, Response

from app.config import settings
from app.database import get_pool

router = APIRouter(prefix="/api", tags=["photos"])

MAX_PHOTOS_PER_PERSON = 6


@router.get("/people/{person_id}/photos")
async def get_person_photos(person_id: str):
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT DISTINCT af."assetId"::text AS asset_id
            FROM asset_face af
            WHERE af."personId"::text = $1 AND af."deletedAt" IS NULL AND af."isVisible" = true
            ORDER BY asset_id
            LIMIT $2
            """,
            person_id,
            MAX_PHOTOS_PER_PERSON,
        )
    return [r["asset_id"] for r in rows]


@router.get("/assets/{asset_id}/thumbnail")
async def get_asset_thumbnail(asset_id: str):
    """Proxies Immich's own thumbnail endpoint using a dedicated, backend-only
    API key (asset.read + asset.view) — the browser never sees an Immich
    credential, only ever talks to familytree-backend."""
    if not settings.immich_api_key:
        raise HTTPException(status_code=503, detail="IMMICH_API_KEY not configured")
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{settings.immich_server_url}/api/assets/{asset_id}/thumbnail",
            params={"size": "thumbnail"},
            headers={"x-api-key": settings.immich_api_key},
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail="Failed to fetch thumbnail")
    return Response(content=resp.content, media_type=resp.headers.get("content-type", "image/jpeg"))
