from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.config import get_settings
from app.db.models import Match
from app.db.session import AsyncSessionLocal
from app.services.matches import record_ball
from app.ws.pubsub import pubsub_bridge

logger = logging.getLogger(__name__)

_LOCK_KEY = "krikbuzz:lock:simulator"
_LOCK_TTL_MS = 10000


class BallSimulator:
    """
    Drives the always-live 'demo' match continuously (every <= 3s, looping forever).
    Uses a Redis leader lock when Redis is active so only ONE instance simulates
    in a 2-instance deployment (G1).
    """

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        settings = get_settings()
        if not settings.simulator_enabled:
            logger.info("Ball simulator disabled via SIMULATOR_ENABLED=false")
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop())
        logger.info(
            "Ball simulator started (match=%s, interval=%.1fs, instance=%s)",
            settings.demo_match_id,
            settings.simulator_interval_seconds,
            settings.instance_id,
        )

    async def _try_acquire_leader(self) -> bool:
        redis_client = pubsub_bridge.redis_client
        if redis_client is None:
            return True
        settings = get_settings()
        try:
            current = await redis_client.get(_LOCK_KEY)
            if current == settings.instance_id:
                await redis_client.pexpire(_LOCK_KEY, _LOCK_TTL_MS)
                return True
            acquired = await redis_client.set(
                _LOCK_KEY, settings.instance_id, nx=True, px=_LOCK_TTL_MS
            )
            return bool(acquired)
        except Exception:
            return True

    async def _run_loop(self) -> None:
        settings = get_settings()
        interval = max(1.0, min(settings.simulator_interval_seconds, 3.0))
        while not self._stop_event.is_set():
            try:
                if await self._try_acquire_leader():
                    async with AsyncSessionLocal() as db:
                        res = await db.execute(
                            select(Match.simulator_paused).where(Match.id == settings.demo_match_id)
                        )
                        paused = res.scalar_one_or_none()
                    if paused is False:
                        await record_ball(settings.demo_match_id, auto_loop=True)
            except Exception as exc:
                logger.warning("Simulator tick error: %s", exc)

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        redis_client = pubsub_bridge.redis_client
        if redis_client is not None:
            settings = get_settings()
            try:
                if await redis_client.get(_LOCK_KEY) == settings.instance_id:
                    await redis_client.delete(_LOCK_KEY)
            except Exception:
                pass


ball_simulator = BallSimulator()
