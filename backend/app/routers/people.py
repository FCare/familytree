import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.config import settings
from app.database import get_pool

router = APIRouter(prefix="/api/people", tags=["people"])


@router.get("")
async def list_people(q: str | None = Query(default=None, description="Filter by name substring")):
    pool = get_pool()
    async with pool.acquire() as conn:
        if q:
            rows = await conn.fetch(
                """
                SELECT p.id::text, p.name, pr.birth_year_estimate, pr.gender, pr.observation_count
                FROM person p
                LEFT JOIN analyze_person_profile pr ON pr.person_id = p.id
                WHERE p.name != '' AND p."isHidden" = false AND p.name ILIKE $1
                ORDER BY p.name
                LIMIT 50
                """,
                f"%{q}%",
            )
        else:
            rows = await conn.fetch(
                """
                SELECT p.id::text, p.name, pr.birth_year_estimate, pr.gender, pr.observation_count
                FROM person p
                LEFT JOIN analyze_person_profile pr ON pr.person_id = p.id
                WHERE p.name != '' AND p."isHidden" = false
                ORDER BY p.name
                """
            )
    return [dict(r) for r in rows]


@router.get("/{person_id}")
async def get_person(person_id: str):
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT p.id::text, p.name, p."birthDate"::text AS birth_date,
                   pr.birth_year_estimate, pr.birth_year_spread,
                   pr.gender, pr.observation_count
            FROM person p
            LEFT JOIN analyze_person_profile pr ON pr.person_id = p.id
            WHERE p.id::text = $1
            """,
            person_id,
        )
        photo_count = await conn.fetchval(
            """
            SELECT COUNT(*) FROM asset_face af
            WHERE af."personId"::text = $1 AND af."deletedAt" IS NULL AND af."isVisible" = true
            """,
            person_id,
        )
    if row is None:
        return {"error": "not found"}
    result = dict(row)
    result["photo_count"] = photo_count
    return result


class BirthDateIn(BaseModel):
    birth_date: str | None  # "YYYY-MM-DD", or null to clear it


@router.put("/{person_id}/birth-date")
async def set_birth_date(person_id: str, body: BirthDateIn):
    """Writes to Immich's own `person.birthDate` — not a custom field of ours —
    via Immich's API (not a raw SQL UPDATE) so its own audit/sync bookkeeping
    stays correct. Uses the same dedicated API key as the thumbnail proxy."""
    if not settings.immich_api_key:
        raise HTTPException(status_code=503, detail="IMMICH_API_KEY not configured")
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.put(
            f"{settings.immich_server_url}/api/people/{person_id}",
            json={"birthDate": body.birth_date},
            headers={"x-api-key": settings.immich_api_key},
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=f"Immich rejected the update: {resp.text}")
    return {"status": "ok"}
