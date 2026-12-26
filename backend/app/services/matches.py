from __future__ import annotations

import asyncio
import random
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cricket import (
    build_match_facts_snapshot,
    compute_innings_scorecard,
    compute_next_predictable_over,
    compute_result_text,
    format_ball_label,
    is_legal_delivery,
    score_prediction,
)
from app.db.models import Ball, InningsSummary, Match, Prediction
from app.db.session import AsyncSessionLocal
from app.services.ai_features import (
    generate_and_publish_commentary,
    generate_and_publish_innings_summary,
)
from app.services.predictions import get_leaderboard
from app.services.push import send_wicket_push
from app.ws.pubsub import pubsub_bridge

LINEUPS: dict[str, dict[str, list[str]]] = {
    "India": {
        "batters": [
            "R. Sharma", "Y. Jaiswal", "V. Kohli", "S. Yadav", "R. Pant",
            "H. Pandya", "R. Jadeja", "A. Patel", "J. Bumrah", "M. Siraj", "A. Singh",
        ],
        "bowlers": ["J. Bumrah", "A. Singh", "H. Pandya", "R. Jadeja", "M. Siraj"],
    },
    "Australia": {
        "batters": [
            "T. Head", "M. Marsh", "S. Smith", "G. Maxwell", "M. Stoinis",
            "T. David", "M. Wade", "P. Cummins", "M. Starc", "A. Zampa", "J. Hazlewood",
        ],
        "bowlers": ["M. Starc", "P. Cummins", "J. Hazlewood", "A. Zampa", "G. Maxwell"],
    },
}


def serialize_ball(b: Ball) -> dict[str, Any]:
    return {
        "seq": b.seq,
        "cycle": b.cycle,
        "innings": b.innings,
        "over": b.over,
        "legalBallInOver": b.legal_ball_in_over,
        "ballLabel": b.ball_label,
        "isLegal": b.is_legal,
        "batter": b.batter,
        "nonStriker": b.non_striker,
        "bowler": b.bowler,
        "runsBatter": b.runs_batter,
        "extrasRuns": b.extras_runs,
        "extraType": b.extra_type,
        "totalRuns": b.total_runs,
        "isWicket": b.is_wicket,
        "wicketType": b.wicket_type,
        "dismissedBatter": b.dismissed_batter,
        "commentary": b.commentary,
        "createdAt": b.created_at.isoformat(),
    }


def _team_order(match: Match, innings: int) -> tuple[str, str]:
    return (match.team_a, match.team_b) if innings == 1 else (match.team_b, match.team_a)


def _generate_random_delivery() -> dict[str, Any]:
    r = random.random()
    if r < 0.055:
        return {"runsBatter": 0, "extrasRuns": 1, "extraType": "wide", "isWicket": False, "wicketType": None}
    if r < 0.085:
        runs = random.choice([0, 1, 4, 6])
        return {"runsBatter": runs, "extrasRuns": 1, "extraType": "no_ball", "isWicket": False, "wicketType": None}
    if r < 0.11:
        return {"runsBatter": 0, "extrasRuns": random.choice([1, 2]), "extraType": random.choice(["bye", "leg_bye"]), "isWicket": False, "wicketType": None}
    if r < 0.18:
        wt = random.choice(["caught", "bowled", "lbw", "caught", "run_out"])
        return {"runsBatter": 0, "extrasRuns": 0, "extraType": None, "isWicket": True, "wicketType": wt}
    if r < 0.36:
        return {"runsBatter": 0, "extrasRuns": 0, "extraType": None, "isWicket": False, "wicketType": None}
    if r < 0.62:
        return {"runsBatter": 1, "extrasRuns": 0, "extraType": None, "isWicket": False, "wicketType": None}
    if r < 0.75:
        return {"runsBatter": 2, "extrasRuns": 0, "extraType": None, "isWicket": False, "wicketType": None}
    if r < 0.90:
        return {"runsBatter": 4, "extrasRuns": 0, "extraType": None, "isWicket": False, "wicketType": None}
    return {"runsBatter": 6, "extrasRuns": 0, "extraType": None, "isWicket": False, "wicketType": None}


def _pick_players(
    batting_team: str,
    bowling_team: str,
    prev_innings_balls: list[dict[str, Any]],
    over_one_indexed: int,
) -> tuple[str, str, str]:
    bat_list = LINEUPS.get(batting_team, LINEUPS["India"])["batters"]
    bowl_list = LINEUPS.get(bowling_team, LINEUPS["Australia"])["bowlers"]
    bowler = bowl_list[(over_one_indexed - 1) % len(bowl_list)]

    if not prev_innings_balls:
        return bat_list[0], bat_list[1], bowler

    dismissed = {
        b["dismissedBatter"] or b["batter"]
        for b in prev_innings_balls
        if b["isWicket"]
    }
    last = prev_innings_balls[-1]
    striker = last["batter"]
    non_striker = last["nonStriker"]

    # Rotate on odd runs xor end of over
    run_swap = (last["totalRuns"] % 2) == 1
    over_swap = last["isLegal"] and last["legalBallInOver"] == 6
    if run_swap != over_swap:
        striker, non_striker = non_striker, striker

    def next_batter(exclude: set[str]) -> str:
        for p in bat_list:
            if p not in exclude:
                return p
        return bat_list[-1]

    if striker in dismissed:
        striker = next_batter(dismissed | {non_striker})
    if non_striker in dismissed:
        non_striker = next_batter(dismissed | {striker})
    return striker, non_striker, bowler


async def _load_cycle_balls(db: AsyncSession, match_id: str, cycle: int) -> list[dict[str, Any]]:
    res = await db.execute(
        select(Ball)
        .where(Ball.match_id == match_id, Ball.cycle == cycle)
        .order_by(Ball.seq.asc())
    )
    return [serialize_ball(b) for b in res.scalars().all()]


def _build_scorecards(match: Match, cycle_balls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scorecards: list[dict[str, Any]] = []
    innings_nums = [1] if match.current_innings == 1 and not any(b["innings"] == 2 for b in cycle_balls) else [1, 2]
    for inn in innings_nums:
        bat, bowl = _team_order(match, inn)
        target = match.target if inn == 2 else None
        scorecards.append(
            compute_innings_scorecard(
                innings=inn,
                batting_team=bat,
                bowling_team=bowl,
                balls=cycle_balls,
                overs_per_innings=match.overs_per_innings,
                target=target,
            )
        )
    return scorecards


async def get_balls_since(db: AsyncSession, match_id: str, since_seq: int) -> list[dict[str, Any]]:
    res = await db.execute(
        select(Ball)
        .where(Ball.match_id == match_id, Ball.seq > since_seq)
        .order_by(Ball.seq.asc())
    )
    return [serialize_ball(b) for b in res.scalars().all()]


async def list_matches(db: AsyncSession) -> list[dict[str, Any]]:
    res = await db.execute(select(Match).order_by(Match.id.asc()))
    matches = list(res.scalars().all())
    out = []
    for m in matches:
        out.append(await _serialize_match_summary(db, m))
    return out


async def _serialize_match_summary(db: AsyncSession, match: Match) -> dict[str, Any]:
    cycle_balls = await _load_cycle_balls(db, match.id, match.cycle)
    scorecards = _build_scorecards(match, cycle_balls)
    inn1 = scorecards[0]
    inn2 = scorecards[1] if len(scorecards) > 1 else None
    current_sc = inn2 if (inn2 is not None and match.current_innings == 2) else inn1
    result_text = compute_result_text(match.team_a, match.team_b, inn1, inn2)
    next_pred = compute_next_predictable_over(
        status=match.status,
        current_innings=match.current_innings,
        overs_per_innings=match.overs_per_innings,
        balls=cycle_balls,
    )
    return {
        "id": match.id,
        "title": match.title,
        "teamA": match.team_a,
        "teamB": match.team_b,
        "oversPerInnings": match.overs_per_innings,
        "status": match.status,
        "cycle": match.cycle,
        "currentInnings": match.current_innings,
        "lastSeq": match.last_seq,
        "target": match.target,
        "simulatorPaused": match.simulator_paused,
        "resultText": result_text,
        "scorecard": {
            "runs": current_sc["runs"],
            "wickets": current_sc["wickets"],
            "overs": current_sc["overs"],
            "runRate": current_sc["runRate"],
            "battingTeam": current_sc["battingTeam"],
            "bowlingTeam": current_sc["bowlingTeam"],
        },
        "nextPredictableOver": next_pred,
    }


async def get_match_detail(db: AsyncSession, match_id: str) -> dict[str, Any]:
    res = await db.execute(select(Match).where(Match.id == match_id))
    match = res.scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    cycle_balls = await _load_cycle_balls(db, match.id, match.cycle)
    scorecards = _build_scorecards(match, cycle_balls)
    summary = await _serialize_match_summary(db, match)

    res_sum = await db.execute(
        select(InningsSummary)
        .where(InningsSummary.match_id == match_id, InningsSummary.cycle == match.cycle)
        .order_by(InningsSummary.innings.asc())
    )
    summaries = [
        {
            "cycle": s.cycle,
            "innings": s.innings,
            "summary": s.summary_text,
            "highlights": s.highlights,
            "createdAt": s.created_at.isoformat(),
        }
        for s in res_sum.scalars().all()
    ]

    return {
        **summary,
        "inningsScorecards": scorecards,
        "inningsSummaries": summaries,
        "recentBalls": list(reversed(cycle_balls[-40:])),
    }


async def get_match_facts(db: AsyncSession, match_id: str) -> dict[str, Any]:
    res = await db.execute(select(Match).where(Match.id == match_id))
    match = res.scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    cycle_balls = await _load_cycle_balls(db, match.id, match.cycle)
    scorecards = _build_scorecards(match, cycle_balls)
    inn1 = scorecards[0]
    inn2 = scorecards[1] if len(scorecards) > 1 else None
    result_text = compute_result_text(match.team_a, match.team_b, inn1, inn2)
    return build_match_facts_snapshot(
        match_title=match.title,
        team_a=match.team_a,
        team_b=match.team_b,
        status=match.status,
        cycle=match.cycle,
        overs_per_innings=match.overs_per_innings,
        current_innings=match.current_innings,
        target=match.target,
        result_text=result_text,
        innings_scorecards=scorecards,
        all_cycle_balls=cycle_balls,
    )


async def record_ball(
    match_id: str,
    *,
    custom_ball: dict[str, Any] | None = None,
    auto_loop: bool = True,
) -> dict[str, Any]:
    """
    Atomically appends one delivery with strictly increasing seq inside a DB transaction.
    After commit: broadcasts type="ball" immediately, then fires async commentary/summary/push.
    """
    over_completed_info: dict[str, Any] | None = None
    innings_completed_sc: dict[str, Any] | None = None
    new_cycle_event: dict[str, Any] | None = None
    ws_ball_payload: dict[str, Any] | None = None
    scorecard_snap: dict[str, Any] | None = None
    wicket_push_payload: dict[str, Any] | None = None
    match_cycle = 1

    async with AsyncSessionLocal() as db:
        # Row lock serializes concurrent ball writers so seq has zero gaps or races
        res = await db.execute(select(Match).where(Match.id == match_id).with_for_update())
        match = res.scalar_one_or_none()
        if match is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

        # Handle looping when match was completed or on innings break
        if match.status == "completed":
            if not auto_loop:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Match already completed")
            match.cycle += 1
            match.current_innings = 1
            match.status = "live"
            match.target = None
            new_cycle_event = {
                "type": "match_cycle",
                "cycle": match.cycle,
                "lastSeq": match.last_seq,
                "message": f"New demo match started (Cycle #{match.cycle}) — sequence continues seamlessly!",
            }
        elif match.status == "innings_break":
            match.current_innings = 2
            match.status = "live"

        match_cycle = match.cycle
        innings = match.current_innings
        batting_team, bowling_team = _team_order(match, innings)

        cycle_balls = await _load_cycle_balls(db, match_id, match.cycle)
        innings_balls = [b for b in cycle_balls if b["innings"] == innings]
        legal_so_far = sum(1 for b in innings_balls if b["isLegal"])

        spec = custom_ball if custom_ball is not None else _generate_random_delivery()
        extra_type = spec.get("extraType")
        is_legal = is_legal_delivery(extra_type)
        runs_batter = int(spec.get("runsBatter", 0))
        extras_runs = int(spec.get("extrasRuns", 0))
        if extra_type in ("wide", "no_ball") and extras_runs == 0:
            extras_runs = 1
        total_runs = runs_batter + extras_runs
        is_wicket = bool(spec.get("isWicket", False))
        wicket_type = spec.get("wicketType") if is_wicket else None
        if is_wicket and not wicket_type:
            wicket_type = "caught"

        over_one_indexed = (legal_so_far // 6) + 1
        legal_before_in_over = legal_so_far % 6
        legal_ball_in_over = legal_before_in_over + (1 if is_legal else 0)
        ball_label = format_ball_label(over_one_indexed, legal_ball_in_over, extra_type)

        striker, non_striker, bowler = _pick_players(
            batting_team, bowling_team, innings_balls, over_one_indexed
        )
        dismissed_batter = (
            (non_striker if wicket_type == "run_out" and random.random() < 0.35 else striker)
            if is_wicket
            else None
        )

        match.last_seq += 1
        new_seq = match.last_seq

        ball_row = Ball(
            match_id=match_id,
            seq=new_seq,
            cycle=match.cycle,
            innings=innings,
            over=over_one_indexed,
            legal_ball_in_over=legal_ball_in_over,
            ball_label=ball_label,
            is_legal=is_legal,
            batter=striker,
            non_striker=non_striker,
            bowler=bowler,
            runs_batter=runs_batter,
            extras_runs=extras_runs,
            extra_type=extra_type,
            total_runs=total_runs,
            is_wicket=is_wicket,
            wicket_type=wicket_type,
            dismissed_batter=dismissed_batter,
            commentary=None,
        )
        db.add(ball_row)
        await db.flush()
        ball_dict = serialize_ball(ball_row)
        all_balls = [*cycle_balls, ball_dict]

        # Recompute accurate scorecard up to this exact delivery
        sc_inn1 = compute_innings_scorecard(
            innings=1,
            batting_team=match.team_a,
            bowling_team=match.team_b,
            balls=all_balls,
            overs_per_innings=match.overs_per_innings,
            target=None,
        )
        sc_inn2 = (
            compute_innings_scorecard(
                innings=2,
                batting_team=match.team_b,
                bowling_team=match.team_a,
                balls=all_balls,
                overs_per_innings=match.overs_per_innings,
                target=match.target,
            )
            if innings == 2
            else None
        )
        current_sc = sc_inn2 if (innings == 2 and sc_inn2 is not None) else sc_inn1

        # Score predictions atomically when an over completes (6th legal ball)
        if is_legal and legal_ball_in_over == 6:
            over_runs = sum(
                b["totalRuns"]
                for b in all_balls
                if b["innings"] == innings and b["over"] == over_one_indexed
            )
            res_preds = await db.execute(
                select(Prediction).where(
                    Prediction.match_id == match_id,
                    Prediction.cycle == match.cycle,
                    Prediction.innings == innings,
                    Prediction.over == over_one_indexed,
                    Prediction.scored_at.is_(None),
                )
            )
            preds = list(res_preds.scalars().all())
            now_dt = datetime.now(timezone.utc)
            actual_bucket = None
            for p in preds:
                scored = score_prediction(p.bucket, over_runs)
                p.actual_runs = over_runs
                p.actual_bucket = scored["actualBucket"]
                p.points_awarded = scored["points"]
                p.scored_at = now_dt
                actual_bucket = scored["actualBucket"]
            if preds:
                over_completed_info = {
                    "innings": innings,
                    "over": over_one_indexed,
                    "actualRuns": over_runs,
                    "actualBucket": actual_bucket,
                }

        # Check innings transition
        result_text: str | None = None
        if current_sc["isComplete"]:
            innings_completed_sc = current_sc
            if innings == 1:
                match.target = current_sc["runs"] + 1
                match.status = "innings_break"
            else:
                match.status = "completed"
                result_text = compute_result_text(match.team_a, match.team_b, sc_inn1, sc_inn2)

        next_pred = compute_next_predictable_over(
            status=match.status,
            current_innings=match.current_innings,
            overs_per_innings=match.overs_per_innings,
            balls=all_balls,
        )

        scorecard_snap = {
            "runs": current_sc["runs"],
            "wickets": current_sc["wickets"],
            "overs": current_sc["overs"],
            "runRate": current_sc["runRate"],
            "innings": innings,
            "cycle": match.cycle,
            "status": match.status,
            "battingTeam": current_sc["battingTeam"],
            "bowlingTeam": current_sc["bowlingTeam"],
            "target": match.target,
            "requiredRuns": current_sc["requiredRuns"],
            "requiredRunRate": current_sc["requiredRunRate"],
            "currentStriker": current_sc["currentStriker"],
            "currentNonStriker": current_sc["currentNonStriker"],
            "currentBowler": current_sc["currentBowler"],
            "resultText": result_text,
        }

        ws_ball_payload = {
            "type": "ball",
            **ball_dict,
            "scorecard": scorecard_snap,
            "nextPredictableOver": next_pred,
        }

        if is_wicket:
            wicket_push_payload = {
                "title": f"WICKET! {batting_team} {current_sc['runs']}/{current_sc['wickets']}",
                "body": f"{dismissed_batter} ({wicket_type.replace('_', ' ')}) off {bowler} at Over {current_sc['overs']}",
                "matchId": match_id,
                "seq": new_seq,
            }

        await db.commit()

    # --- Post-commit realtime fan-out (never blocks on AI) ---
    if new_cycle_event:
        await pubsub_bridge.publish(match_id, new_cycle_event)

    await pubsub_bridge.publish(match_id, ws_ball_payload)

    if over_completed_info:
        async with AsyncSessionLocal() as db:
            lb = await get_leaderboard(db, match_id)
        await pubsub_bridge.publish(
            match_id,
            {
                "type": "leaderboard",
                **over_completed_info,
                "leaderboard": lb["leaderboard"],
            },
        )

    # Fire-and-forget async tasks: AI commentary, G2 innings summary, Bonus wicket push
    asyncio.create_task(generate_and_publish_commentary(match_id, ball_dict, scorecard_snap))

    if innings_completed_sc:
        asyncio.create_task(
            generate_and_publish_innings_summary(match_id, match_cycle, innings_completed_sc)
        )

    if wicket_push_payload:
        asyncio.create_task(send_wicket_push(match_id, wicket_push_payload))

    return ws_ball_payload


async def set_simulator_paused(match_id: str, paused: bool) -> dict[str, Any]:
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(Match).where(Match.id == match_id))
        match = res.scalar_one_or_none()
        if match is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
        match.simulator_paused = paused
        status_val = match.status
        await db.commit()
    await pubsub_bridge.publish(match_id, {"type": "status", "status": status_val, "simulatorPaused": paused})
    return {"matchId": match_id, "status": status_val, "simulatorPaused": paused}


async def reset_match_cycle(match_id: str) -> dict[str, Any]:
    """Starts a fresh match cycle while keeping seq strictly monotonically increasing."""
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(Match).where(Match.id == match_id).with_for_update())
        match = res.scalar_one_or_none()
        if match is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
        match.cycle += 1
        match.current_innings = 1
        match.status = "live"
        match.target = None
        match.simulator_paused = False
        cycle = match.cycle
        last_seq = match.last_seq
        await db.commit()
    event = {
        "type": "match_cycle",
        "cycle": cycle,
        "lastSeq": last_seq,
        "message": f"Match reset to fresh Cycle #{cycle} (seq continues at {last_seq}).",
    }
    await pubsub_bridge.publish(match_id, event)
    return event
