from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app.api.routes import router as api_router
from app.config import get_settings
from app.db.models import Match
from app.db.seed import seed_database
from app.db.session import AsyncSessionLocal
from app.services.matches import get_balls_since
from app.services.simulator import ball_simulator
from app.ws.hub import ws_hub
from app.ws.pubsub import pubsub_bridge

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await seed_database()
    await pubsub_bridge.start(ws_hub.broadcast_raw)
    await ball_simulator.start()
    yield
    await ball_simulator.stop()
    await pubsub_bridge.stop()


settings = get_settings()

app = FastAPI(
    title="Krikbuzz Live API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins if settings.cors_origins else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    matchId: str = Query(default="demo"),
    since: int = Query(default=0, ge=0),
) -> None:
    await websocket.accept()

    # Validate match exists
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(Match.id).where(Match.id == matchId))
        if res.scalar_one_or_none() is None:
            await websocket.send_json({"type": "error", "message": f"Match '{matchId}' not found"})
            await websocket.close(code=1008)
            return

    # Step 1: Register in 'replaying' state BEFORE querying DB so zero live balls are lost
    conn = ws_hub.register_replaying(websocket, matchId, since_seq=since)
    try:
        # Step 2: Query every missed ball after 'since' in ascending seq order
        async with AsyncSessionLocal() as db:
            missed_balls = await get_balls_since(db, matchId, since)
        replayed = [{"type": "ball", **b} for b in missed_balls]

        # Step 3: Stream missed balls, then drain concurrent liveBuffer with dedup, then switch to 'live'
        await ws_hub.complete_replay(conn, replayed)

        # Keep socket alive & handle client ping/keepalive frames
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("WS connection closed (%s): %s", matchId, exc)
    finally:
        ws_hub.unregister(conn)
