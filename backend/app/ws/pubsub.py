from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any
import redis.asyncio as aioredis

from app.config import get_settings

logger = logging.getLogger(__name__)

MessageHandler = Callable[[str, str], Awaitable[None]]  # (match_id, pre_serialized_json)


class PubSubBridge:
    """
    Redis Pub/Sub bridge enabling G1 horizontal WS fan-out across 2+ FastAPI instances.
    Gracefully falls back to in-process dispatch if Redis is unreachable.
    """

    def __init__(self) -> None:
        self._redis: aioredis.Redis | None = None
        self._sub_client: aioredis.Redis | None = None
        self._listener_task: asyncio.Task[None] | None = None
        self._handler: MessageHandler | None = None
        self._use_redis = False

    @property
    def redis_client(self) -> aioredis.Redis | None:
        return self._redis if self._use_redis else None

    @property
    def mode(self) -> str:
        return "redis" if self._use_redis else "memory"

    async def start(self, on_message: MessageHandler) -> None:
        self._handler = on_message
        settings = get_settings()
        try:
            client = aioredis.from_url(settings.redis_url, decode_responses=True)
            await client.ping()
            sub_client = aioredis.from_url(settings.redis_url, decode_responses=True)
            self._redis = client
            self._sub_client = sub_client
            self._use_redis = True
            self._listener_task = asyncio.create_task(self._listen_loop())
            logger.info("PubSubBridge connected to Redis (%s)", settings.redis_url)
        except Exception as exc:
            logger.warning("Redis unavailable (%s); falling back to in-memory Pub/Sub.", exc)
            self._use_redis = False

    async def _listen_loop(self) -> None:
        assert self._sub_client is not None
        pubsub = self._sub_client.pubsub()
        await pubsub.psubscribe("krikbuzz:match:*")
        try:
            async for message in pubsub.listen():
                if message.get("type") != "pmessage":
                    continue
                channel: str = message.get("channel", "")
                raw_data: str = message.get("data", "")
                match_id = channel.removeprefix("krikbuzz:match:")
                if match_id and raw_data and self._handler:
                    await self._handler(match_id, raw_data)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.exception("Redis listener loop crashed: %s", exc)
        finally:
            await pubsub.punsubscribe("krikbuzz:match:*")
            await pubsub.aclose()

    async def publish(self, match_id: str, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, separators=(",", ":"), default=str)
        if self._use_redis and self._redis is not None:
            try:
                await self._redis.publish(f"krikbuzz:match:{match_id}", raw)
                return
            except Exception as exc:
                logger.warning("Redis publish failed (%s); dispatching locally.", exc)
        if self._handler:
            await self._handler(match_id, raw)

    async def stop(self) -> None:
        if self._listener_task:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass
            self._listener_task = None
        if self._sub_client:
            await self._sub_client.aclose()
            self._sub_client = None
        if self._redis:
            await self._redis.aclose()
            self._redis = None
        self._use_redis = False


pubsub_bridge = PubSubBridge()
