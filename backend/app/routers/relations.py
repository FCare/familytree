from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.database import get_pool
from app.relations_logic import ALL_KINDS, kind_to_storage, storage_to_kind

router = APIRouter(prefix="/api", tags=["relations"])


@router.get("/people/{person_id}/relations")
async def get_relations(person_id: str):
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT r.person_id_a::text AS person_id_a, r.person_id_b::text AS person_id_b,
                   r.relation_type, r.confidence, r.co_occurrence_count, r.verified, r.inferred,
                   CASE WHEN r.person_id_a::text = $1 THEN pb.id::text ELSE pa.id::text END AS other_id,
                   CASE WHEN r.person_id_a::text = $1 THEN pb.name ELSE pa.name END AS other_name
            FROM analyze_person_relation r
            JOIN person pa ON pa.id = r.person_id_a
            JOIN person pb ON pb.id = r.person_id_b
            WHERE r.person_id_a::text = $1 OR r.person_id_b::text = $1
            """,
            person_id,
        )
    relations = []
    for r in rows:
        source = "verified" if r["verified"] else ("inferred" if r["inferred"] else "heuristic")
        relations.append(
            {
                "other_id": r["other_id"],
                "other_name": r["other_name"],
                "kind": storage_to_kind(person_id, r["person_id_a"], r["relation_type"]),
                "source": source,
                "confidence": r["confidence"],
                "co_occurrence_count": r["co_occurrence_count"],
            }
        )
    # Sorted by name only (not by source/confidence): confirming or editing a row
    # changes its source/confidence, and a source-based sort would make it jump
    # elsewhere in the list right as the user interacts with it.
    relations.sort(key=lambda r: r["other_name"])
    return relations


@router.get("/people/{person_id}/visual-hints")
async def get_visual_hints(person_id: str):
    """Per-photo visual observations from the vision model, aggregated. Distinct
    from analyze_person_relation: this is the raw ###RELATION signal, shown here
    even below the surfacing threshold used by the Rust side's global report, so
    a human reviewing one specific person can see the full picture."""
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT
              CASE WHEN o.person_id_a::text = $1 THEN pb.id::text ELSE pa.id::text END AS other_id,
              CASE WHEN o.person_id_a::text = $1 THEN pb.name ELSE pa.name END AS other_name,
              o.relation_type,
              COUNT(DISTINCT o.asset_id) AS photo_count
            FROM analyze_relation_observation o
            JOIN person pa ON pa.id = o.person_id_a
            JOIN person pb ON pb.id = o.person_id_b
            WHERE o.person_id_a::text = $1 OR o.person_id_b::text = $1
            GROUP BY other_id, other_name, o.relation_type
            ORDER BY photo_count DESC
            """,
            person_id,
        )
    return [dict(r) for r in rows]


@router.get("/insights/contradictions")
async def get_contradictions():
    """Mirrors people::detect_relation_contradictions: heuristic siblings/cousins
    pairs that also (heuristically or verified/inferred) share a child — a
    strong signal they're actually a couple, not siblings. Read-only, same as
    the Rust side; the human decides whether to act on it."""
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH candidates AS (
                SELECT person_id_a, person_id_b, relation_type
                FROM analyze_person_relation
                WHERE verified = false AND inferred = false AND relation_type IN ('siblings', 'cousins')
                  AND confidence >= 0.8
            ),
            parents AS (
                SELECT
                    CASE WHEN relation_type = 'a_parent_of_b' THEN person_id_a ELSE person_id_b END AS parent_id,
                    CASE WHEN relation_type = 'a_parent_of_b' THEN person_id_b ELSE person_id_a END AS child_id
                FROM analyze_person_relation
                WHERE relation_type IN ('a_parent_of_b', 'b_parent_of_a')
                  AND (verified OR inferred OR confidence >= 0.8)
            )
            SELECT c.person_id_a::text AS id_a, c.person_id_b::text AS id_b, c.relation_type,
                   pa.name AS name_a, pb.name AS name_b, p1.child_id::text AS shared_child_id,
                   pc.name AS shared_child_name
            FROM candidates c
            JOIN parents p1 ON p1.parent_id = c.person_id_a
            JOIN parents p2 ON p2.parent_id = c.person_id_b AND p2.child_id = p1.child_id
            JOIN person pa ON pa.id = c.person_id_a
            JOIN person pb ON pb.id = c.person_id_b
            JOIN person pc ON pc.id = p1.child_id
            """
        )
    return [dict(r) for r in rows]


@router.get("/insights/visual-hints")
async def get_global_visual_hints(min_photos: int = 3, min_agreement: float = 0.7):
    """Mirrors people::detect_visual_relation_hints, site-wide."""
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            WITH per_pair_type AS (
                SELECT person_id_a, person_id_b, relation_type, COUNT(DISTINCT asset_id) AS agreement_count
                FROM analyze_relation_observation
                GROUP BY person_id_a, person_id_b, relation_type
            ),
            per_pair_total AS (
                SELECT person_id_a, person_id_b, COUNT(DISTINCT asset_id) AS photo_count
                FROM analyze_relation_observation
                GROUP BY person_id_a, person_id_b
            )
            SELECT pa.name AS name_a, pb.name AS name_b, t.person_id_a::text AS id_a, t.person_id_b::text AS id_b,
                   t.relation_type, tot.photo_count, t.agreement_count
            FROM per_pair_type t
            JOIN per_pair_total tot ON tot.person_id_a = t.person_id_a AND tot.person_id_b = t.person_id_b
            JOIN person pa ON pa.id = t.person_id_a
            JOIN person pb ON pb.id = t.person_id_b
            WHERE tot.photo_count >= $1
              AND t.agreement_count::float8 / tot.photo_count >= $2
              AND NOT EXISTS (
                  SELECT 1 FROM analyze_person_relation r
                  WHERE r.person_id_a = t.person_id_a AND r.person_id_b = t.person_id_b AND (r.verified OR r.inferred)
              )
            ORDER BY tot.photo_count DESC
            """,
            min_photos,
            min_agreement,
        )
    return [dict(r) for r in rows]


class RelationIn(BaseModel):
    person_a_id: str
    person_b_id: str
    kind: str


@router.post("/relations")
async def create_relation(body: RelationIn):
    if body.kind not in ALL_KINDS:
        raise HTTPException(status_code=400, detail=f"Unknown kind '{body.kind}'. Valid: {sorted(ALL_KINDS)}")
    if body.person_a_id == body.person_b_id:
        raise HTTPException(status_code=400, detail="A person cannot have a relation with themselves")

    id_a, id_b, relation_type = kind_to_storage(body.person_a_id, body.person_b_id, body.kind)

    pool = get_pool()
    async with pool.acquire() as conn:
        exists = await conn.fetchval("SELECT 1 FROM person WHERE id::text = $1", id_a)
        if not exists:
            raise HTTPException(status_code=404, detail=f"Person {id_a} not found")
        exists = await conn.fetchval("SELECT 1 FROM person WHERE id::text = $1", id_b)
        if not exists:
            raise HTTPException(status_code=404, detail=f"Person {id_b} not found")

        await conn.execute(
            """
            INSERT INTO analyze_person_relation
                (person_id_a, person_id_b, relation_type, confidence, co_occurrence_count, updated_at, verified, inferred)
            VALUES ($1::text::uuid, $2::text::uuid, $3, 1.0, 0, now(), true, false)
            ON CONFLICT (person_id_a, person_id_b) DO UPDATE
            SET relation_type = EXCLUDED.relation_type, confidence = 1.0, verified = true,
                inferred = false, updated_at = now()
            """,
            id_a,
            id_b,
            relation_type,
        )
    return {"status": "ok", "stored_as": relation_type}


@router.delete("/relations/{person_a_id}/{person_b_id}")
async def delete_relation(person_a_id: str, person_b_id: str):
    lo, hi = sorted([person_a_id, person_b_id])
    pool = get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM analyze_person_relation WHERE person_id_a::text = $1 AND person_id_b::text = $2",
            lo,
            hi,
        )
    return {"status": "ok", "deleted": result}
