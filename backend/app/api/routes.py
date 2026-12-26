from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AskRequest,
    ChatRequest,
    LoginRequest,
    PredictionRequest,
    PushSubscribeRequest,
    SignupRequest,
    SimulateRequest,
)
from app.config import get_settings
from app.core.security import (
    create_access_token,
    get_optional_user,
    hash_password,
    require_admin,
    require_user,
    serialize_user,
    verify_password,
)
from app.db.models import Match, PushSubscription, User
from app.db.session import get_db
from app.services.ai_features import answer_match_question
from app.services.chat import get_recent_chat, post_chat_message
from app.services.matches import (
    get_balls_since,
    get_match_detail,
    get_match_facts,
    list_matches,
    record_ball,
    reset_match_cycle,
    set_simulator_paused,
)
from app.services.predictions import create_prediction, get_leaderboard
from app.ws.hub import ws_hub
from app.ws.pubsub import pubsub_bridge

router = APIRouter(prefix="/api")


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
async def health_ready(db: AsyncSession = Depends(get_db)) -> dict:
    settings = get_settings()
    await db.execute(select(1))
    return {
        "status": "ok",
        "instanceId": settings.instance_id,
        "pubsubMode": pubsub_bridge.mode,
        "wsConnections": ws_hub.total_connections(),
    }


# --- M1: Auth & Roles ---


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
async def signup(body: SignupRequest, db: AsyncSession = Depends(get_db)) -> dict:
    email = body.email.lower().strip()
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        )

    # Always enforce role='fan' server-side regardless of any client input
    user = User(
        email=email,
        password_hash=hash_password(body.password),
        name=body.name.strip(),
        role="fan",
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user)
    return {"token": token, "user": serialize_user(user)}


@router.post("/auth/login")
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)) -> dict:
    email = body.email.lower().strip()
    res = await db.execute(select(User).where(User.email == email))
    user = res.scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token = create_access_token(user)
    return {"token": token, "user": serialize_user(user)}


@router.get("/auth/me")
async def me(user: User = Depends(require_user)) -> dict:
    return {"user": serialize_user(user)}


# --- M2: Matches & Sequenced Ball Feed ---


@router.get("/matches")
async def matches_list(db: AsyncSession = Depends(get_db)) -> dict:
    return {"matches": await list_matches(db)}


@router.get("/matches/{match_id}")
async def match_detail(match_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    return await get_match_detail(db, match_id)


@router.get("/matches/{match_id}/balls")
async def match_balls(
    match_id: str,
    since: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(select(Match.id).where(Match.id == match_id))
    if res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    balls = await get_balls_since(db, match_id, since)
    return {"balls": balls}


# --- M4: Predictions & Leaderboard ---


@router.post("/matches/{match_id}/predictions", status_code=status.HTTP_201_CREATED)
async def submit_prediction(
    match_id: str,
    body: PredictionRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    pred = await create_prediction(
        db,
        match_id=match_id,
        user=user,
        innings=body.innings,
        over=body.over,
        bucket=body.bucket,
    )
    return {"prediction": pred}


@router.get("/matches/{match_id}/leaderboard")
async def match_leaderboard(
    match_id: str,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await get_leaderboard(db, match_id, user_id=user.id if user else None)


# --- M5: Fan Chat (Rate Limit + AI Moderation) ---


@router.get("/matches/{match_id}/chat")
async def chat_history(
    match_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return {"messages": await get_recent_chat(db, match_id, limit=limit)}


@router.post("/matches/{match_id}/chat", status_code=status.HTTP_201_CREATED)
async def chat_post(
    match_id: str,
    body: ChatRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(select(Match.id).where(Match.id == match_id))
    if res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    msg = await post_chat_message(db, match_id=match_id, user=user, text=body.text)
    return {"message": msg}


# --- M6b: Grounded "Ask the Match" ---


@router.post("/matches/{match_id}/ask")
async def ask_match(
    match_id: str,
    body: AskRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    facts = await get_match_facts(db, match_id)
    return await answer_match_question(body.question, facts)


# --- Admin-Only Simulator Control ---


@router.post("/matches/{match_id}/simulate")
async def simulate_match(
    match_id: str,
    body: SimulateRequest | None = None,
    admin: User = Depends(require_admin),
) -> dict:
    req = body or SimulateRequest()
    if req.action == "pause":
        return await set_simulator_paused(match_id, True)
    if req.action == "resume":
        return await set_simulator_paused(match_id, False)
    if req.action == "reset":
        return await reset_match_cycle(match_id)

    balls = []
    custom = req.ball.model_dump() if req.ball else None
    for _ in range(req.count):
        balls.append(await record_ball(match_id, custom_ball=custom, auto_loop=True))
    return {"balls": balls, "count": len(balls)}


# --- Bonus: Web Push Wicket Alerts ---


@router.get("/push/vapid-public-key")
async def push_public_key() -> dict:
    settings = get_settings()
    return {
        "enabled": bool(settings.vapid_public_key and settings.vapid_private_key),
        "publicKey": settings.vapid_public_key or None,
    }


@router.post("/push/subscribe", status_code=status.HTTP_201_CREATED)
async def push_subscribe(
    body: PushSubscribeRequest,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = (
        pg_insert(PushSubscription)
        .values(
            match_id=body.matchId,
            user_id=user.id if user else None,
            endpoint=body.endpoint,
            p256dh=body.keys.p256dh,
            auth=body.keys.auth,
        )
        .on_conflict_do_update(
            index_elements=[PushSubscription.endpoint],
            set_={
                "match_id": body.matchId,
                "user_id": user.id if user else None,
                "p256dh": body.keys.p256dh,
                "auth": body.keys.auth,
            },
        )
    )
    await db.execute(stmt)
    await db.commit()
    return {"subscribed": True}
