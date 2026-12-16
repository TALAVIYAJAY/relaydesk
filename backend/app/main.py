from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import get_settings
from app.db import AsyncSessionLocal
from app.realtime import hub
from app.redis_client import close_redis, get_redis
from app.routers import agents, auth, conversations, inboxes, widget, ws

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    hub.start()
    yield
    await hub.stop()
    await close_redis()


app = FastAPI(title="RelayDesk API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(inboxes.router)
app.include_router(agents.router)
app.include_router(widget.router)
app.include_router(conversations.router)
app.include_router(ws.router)


@app.get("/health")
async def health():
    db_ok = False
    redis_ok = False
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        pass
    try:
        await get_redis().ping()
        redis_ok = True
    except Exception:
        pass
    return {"status": "ok" if (db_ok and redis_ok) else "degraded", "instance": settings.instance_id, "db": db_ok, "redis": redis_ok}
