from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import close_pool, init_pool
from app.routers import people, photos, relations, reprocess


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_pool()
    yield
    await close_pool()


app = FastAPI(title="familytree", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(people.router)
app.include_router(relations.router)
app.include_router(reprocess.router)
app.include_router(photos.router)


@app.get("/health")
async def health():
    return {"status": "ok"}
