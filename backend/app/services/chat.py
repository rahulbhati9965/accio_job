from __future__ import annotations

import json
import re
import time
from collections import defaultdict, deque
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChatMessage, User
from app.services.ai_provider import llm_provider
from app.ws.pubsub import pubsub_bridge

# M5: 5 messages per 10 seconds per (user, match)
RATE_LIMIT_MAX = 5
RATE_LIMIT_WINDOW_SEC = 10.0

_memory_buckets: dict[str, deque[float]] = defaultdict(deque)


async def check_chat_rate_limit(match_id: str, user_id: str) -> None:
    now = time.time()
    key = f"krikbuzz:rl:chat:{match_id}:{user_id}"
    redis_client = pubsub_bridge.redis_client

    if redis_client is not None:
        try:
            cutoff = now - RATE_LIMIT_WINDOW_SEC
            pipe = redis_client.pipeline()
            pipe.zremrangebyscore(key, 0, cutoff)
            pipe.zcard(key)
            _, count = await pipe.execute()
            if count >= RATE_LIMIT_MAX:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded: max 5 messages per 10 seconds",
                    headers={"Retry-After": "10"},
                )
            member = f"{now}:{time.monotonic_ns()}"
            pipe = redis_client.pipeline()
            pipe.zadd(key, {member: now})
            pipe.expire(key, int(RATE_LIMIT_WINDOW_SEC) + 2)
            await pipe.execute()
            return
        except HTTPException:
            raise
        except Exception:
            pass  # Fall through to in-memory limiter if Redis hiccups

    dq = _memory_buckets[key]
    cutoff = now - RATE_LIMIT_WINDOW_SEC
    while dq and dq[0] <= cutoff:
        dq.popleft()
    if len(dq) >= RATE_LIMIT_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded: max 5 messages per 10 seconds",
            headers={"Retry-After": "10"},
        )
    dq.append(now)


# --- Two-layer chat moderation (M5) ---

_ABUSE_PATTERNS = [
    r"\b(idiot|moron|stupid|dumbass|loser|trash|scum|bastard|bitch|fuck\w*|shit\w*|asshole|dickhead|motherf\w*|cunt|slut|whore|retard\w*|chutiya\w*|mc|bc|bhenchod\w*|madarchod\w*|harami|kutta|gandu)\b",
    r"\b(kill yourself|kys|go die|i will kill|murder you|rape|terrorist)\b",
    r"\b(scam|free crypto|click here|bit\.ly/|t\.me/)\b",
]
_ABUSE_RE = re.compile("|".join(_ABUSE_PATTERNS), re.IGNORECASE)

_LEET_MAP = str.maketrans({"@": "a", "4": "a", "3": "e", "1": "i", "!": "i", "0": "o", "$": "s", "5": "s", "*": ""})


def _normalize_text(text: str) -> str:
    cleaned = re.sub(r"[\u200b-\u200f\ufeff]", "", text.lower())
    cleaned = re.sub(r"(.)\1{2,}", r"\1\1", cleaned)
    return cleaned.translate(_LEET_MAP)


async def moderate_chat_text(text: str) -> dict[str, Any]:
    normalized = _normalize_text(text)
    if _ABUSE_RE.search(text) or _ABUSE_RE.search(normalized):
        return {
            "allowed": False,
            "category": "abuse",
            "reason": "Message contains abusive, hateful, or spam language.",
        }

    if llm_provider.is_configured():
        system_prompt = (
            "You are a sports live-chat moderator. Classify whether the user message is safe "
            "for a family-friendly cricket chat. Block harassment, slurs, profanity, hate speech, "
            "threats, or spam. Allow normal sports banter like 'what a terrible ball' or 'unlucky'. "
            'Return strict JSON: {"allowed": true|false, "category": "safe|harassment|hate|profanity|spam", "reason": "..."}'
        )
        result = await llm_provider.generate_json(
            system_prompt=system_prompt,
            user_prompt=json.dumps({"message": text}),
            temperature=0.0,
            timeout=1.5,
        )
        if result and isinstance(result.get("allowed"), bool) and not result["allowed"]:
            return {
                "allowed": False,
                "category": str(result.get("category") or "abuse"),
                "reason": str(result.get("reason") or "Flagged by AI moderation."),
            }

    return {"allowed": True, "category": "safe", "reason": ""}


async def post_chat_message(
    db: AsyncSession,
    *,
    match_id: str,
    user: User,
    text: str,
) -> dict[str, Any]:
    await check_chat_rate_limit(match_id, user.id)

    verdict = await moderate_chat_text(text)
    if not verdict["allowed"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "Message blocked by moderation",
                "category": verdict["category"],
                "reason": verdict["reason"],
            },
        )

    msg = ChatMessage(
        match_id=match_id,
        user_id=user.id,
        user_name=user.name,
        text=text.strip(),
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)

    payload = {
        "id": msg.id,
        "matchId": msg.match_id,
        "userId": msg.user_id,
        "userName": msg.user_name,
        "text": msg.text,
        "createdAt": msg.created_at.isoformat(),
    }
    await pubsub_bridge.publish(match_id, {"type": "chat", **payload})
    return payload


async def get_recent_chat(db: AsyncSession, match_id: str, limit: int = 50) -> list[dict[str, Any]]:
    res = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.match_id == match_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(min(max(limit, 1), 100))
    )
    rows = list(reversed(res.scalars().all()))
    return [
        {
            "id": r.id,
            "matchId": r.match_id,
            "userId": r.user_id,
            "userName": r.user_name,
            "text": r.text,
            "createdAt": r.created_at.isoformat(),
        }
        for r in rows
    ]
