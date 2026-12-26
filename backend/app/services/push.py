from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from pywebpush import WebPushException, webpush
from sqlalchemy import delete, select

from app.config import get_settings
from app.db.models import PushSubscription
from app.db.session import AsyncSessionLocal

logger = logging.getLogger(__name__)


async def send_wicket_push(match_id: str, payload: dict[str, Any]) -> None:
    """Send Web Push notifications to subscribers when a wicket falls (Bonus)."""
    settings = get_settings()
    if not settings.vapid_public_key or not settings.vapid_private_key:
        return

    async with AsyncSessionLocal() as db:
        res = await db.execute(
            select(PushSubscription).where(PushSubscription.match_id == match_id)
        )
        subs = list(res.scalars().all())

    if not subs:
        return

    encoded = json.dumps(payload, separators=(",", ":"))
    vapid_claims = {"sub": settings.vapid_subject}
    expired_endpoints: list[str] = []

    def _dispatch(sub: PushSubscription) -> str | None:
        try:
            webpush(
                subscription_info={
                    "endpoint": sub.endpoint,
                    "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                },
                data=encoded,
                vapid_private_key=settings.vapid_private_key,
                vapid_claims=vapid_claims,
                ttl=30,
            )
            return None
        except WebPushException as exc:
            status_code = getattr(exc.response, "status_code", None)
            if status_code in (404, 410):
                return sub.endpoint
            logger.warning("WebPush failed: %s", exc)
            return None
        except Exception as exc:
            logger.warning("WebPush error: %s", exc)
            return None

    results = await asyncio.gather(*(asyncio.to_thread(_dispatch, s) for s in subs))
    expired_endpoints = [ep for ep in results if ep]

    if expired_endpoints:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(PushSubscription).where(PushSubscription.endpoint.in_(expired_endpoints))
            )
            await db.commit()
