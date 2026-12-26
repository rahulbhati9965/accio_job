from __future__ import annotations

from typing import Any
from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Ball, Match, Prediction, User


def serialize_prediction(p: Prediction) -> dict[str, Any]:
    return {
        "id": p.id,
        "matchId": p.match_id,
        "cycle": p.cycle,
        "userId": p.user_id,
        "innings": p.innings,
        "over": p.over,
        "bucket": p.bucket,
        "actualRuns": p.actual_runs,
        "actualBucket": p.actual_bucket,
        "pointsAwarded": p.points_awarded,
        "scoredAt": p.scored_at.isoformat() if p.scored_at else None,
        "createdAt": p.created_at.isoformat(),
    }


async def create_prediction(
    db: AsyncSession,
    *,
    match_id: str,
    user: User,
    innings: int,
    over: int,
    bucket: str,
) -> dict[str, Any]:
    res = await db.execute(select(Match).where(Match.id == match_id))
    match = res.scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    if match.status == "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Predictions are closed because the match is completed",
        )

    if over < 1 or over > match.overs_per_innings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Over must be between 1 and {match.overs_per_innings}",
        )

    if innings < match.current_innings:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Innings {innings} has already ended",
        )

    # Strict lock rule: locked as soon as ANY delivery of (cycle, innings, over) exists
    started = await db.execute(
        select(Ball.id)
        .where(
            Ball.match_id == match_id,
            Ball.cycle == match.cycle,
            Ball.innings == innings,
            Ball.over == over,
        )
        .limit(1)
    )
    if started.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Predictions for Innings {innings} Over {over} are locked (over already started)",
        )

    pred = Prediction(
        match_id=match_id,
        cycle=match.cycle,
        user_id=user.id,
        innings=innings,
        over=over,
        bucket=bucket,
    )
    db.add(pred)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"You already submitted a prediction for Innings {innings} Over {over}",
        ) from exc

    await db.refresh(pred)
    return serialize_prediction(pred)


async def get_leaderboard(
    db: AsyncSession,
    match_id: str,
    *,
    user_id: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(
            Prediction.user_id,
            User.name,
            func.coalesce(func.sum(Prediction.points_awarded), 0).label("points"),
            func.coalesce(func.sum(case((Prediction.points_awarded == 10, 1), else_=0)), 0).label("exact_hits"),
            func.coalesce(func.sum(case((Prediction.points_awarded == 3, 1), else_=0)), 0).label("adjacent_hits"),
            func.count(Prediction.id).label("total_predictions"),
        )
        .join(User, User.id == Prediction.user_id)
        .where(Prediction.match_id == match_id)
        .group_by(Prediction.user_id, User.name)
        .order_by(
            func.coalesce(func.sum(Prediction.points_awarded), 0).desc(),
            func.coalesce(func.sum(case((Prediction.points_awarded == 10, 1), else_=0)), 0).desc(),
            User.name.asc(),
        )
        .limit(50)
    )

    rows = (await db.execute(stmt)).all()
    entries: list[dict[str, Any]] = []
    me: dict[str, Any] | None = None
    for idx, row in enumerate(rows, start=1):
        entry = {
            "rank": idx,
            "userId": row.user_id,
            "name": row.name,
            "points": int(row.points),
            "exactHits": int(row.exact_hits),
            "adjacentHits": int(row.adjacent_hits),
            "totalPredictions": int(row.total_predictions),
        }
        entries.append(entry)
        if user_id and row.user_id == user_id:
            me = entry

    my_predictions: list[dict[str, Any]] = []
    if user_id:
        res_p = await db.execute(
            select(Prediction)
            .where(Prediction.match_id == match_id, Prediction.user_id == user_id)
            .order_by(Prediction.created_at.desc())
            .limit(20)
        )
        my_predictions = [serialize_prediction(p) for p in res_p.scalars().all()]

    return {
        "matchId": match_id,
        "leaderboard": entries,
        "me": me,
        "myPredictions": my_predictions,
    }
