from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.cricket import verify_numeric_grounding
from app.db.models import Ball, InningsSummary
from app.db.session import AsyncSessionLocal
from app.services.ai_provider import llm_provider
from app.ws.pubsub import pubsub_bridge

logger = logging.getLogger(__name__)

# Bounded background queue so AI commentary NEVER blocks the live ball feed (M6a)
_commentary_sem = asyncio.Semaphore(2)


def _deterministic_commentary(ball: dict[str, Any], scorecard: dict[str, Any]) -> str:
    batter = ball["batter"]
    bowler = ball["bowler"]
    runs_bat = ball["runsBatter"]
    extra = ball["extraType"]
    if ball["isWicket"]:
        wt = (ball.get("wicketType") or "out").replace("_", " ")
        return (
            f"OUT! {ball.get('dismissedBatter') or batter} is {wt} off {bowler}; "
            f"{scorecard['battingTeam']} are {scorecard['runs']}/{scorecard['wickets']}."
        )
    if extra == "wide":
        return f"Wide down the leg side from {bowler}, {ball['totalRuns']} extra run added."
    if extra == "no_ball":
        if runs_bat >= 4:
            return f"No-ball punished by {batter} for {runs_bat} off {bowler} — free hit coming up!"
        return f"Overstepped by {bowler} — no-ball called, {ball['totalRuns']} total runs added."
    if extra == "bye":
        return f"Beaten past the bat, batters sneak {ball['extrasRuns']} bye(s) off {bowler}."
    if extra == "leg_bye":
        return f"Off the pad and away for {ball['extrasRuns']} leg bye(s) off {bowler}."
    if runs_bat == 6:
        return f"SIX! {batter} launches {bowler} high over the rope — huge strike!"
    if runs_bat == 4:
        return f"FOUR! {batter} finds the gap cleanly against {bowler}."
    if runs_bat == 0:
        return f"Dot ball! Tight line from {bowler} keeps {batter} quiet."
    return f"{batter} rotates strike with {runs_bat} run{'s' if runs_bat != 1 else ''} off {bowler}."


async def generate_and_publish_commentary(
    match_id: str,
    ball: dict[str, Any],
    scorecard: dict[str, Any],
) -> None:
    """Background task: generate 1-line grounded commentary, persist, and broadcast."""
    async with _commentary_sem:
        ball_facts = {
            "ballLabel": ball["ballLabel"],
            "batter": ball["batter"],
            "bowler": ball["bowler"],
            "runsBatter": ball["runsBatter"],
            "extrasRuns": ball["extrasRuns"],
            "extraType": ball["extraType"],
            "totalRuns": ball["totalRuns"],
            "isWicket": ball["isWicket"],
            "wicketType": ball.get("wicketType"),
            "dismissedBatter": ball.get("dismissedBatter"),
            "score": f"{scorecard['runs']}/{scorecard['wickets']}",
            "overs": scorecard["overs"],
        }

        commentary: str | None = None
        if llm_provider.is_configured():
            system_prompt = (
                "You are a crisp T20 cricket commentator. Write EXACTLY one vivid commentary line "
                "(max 24 words) using ONLY the JSON facts provided. Never mention career stats, "
                "stadium, weather, ball speed, or any number not present in the facts. "
                'Return strict JSON: {"commentary": "..."}'
            )
            result = await llm_provider.generate_json(
                system_prompt=system_prompt,
                user_prompt=json.dumps(ball_facts),
                temperature=0.3,
                timeout=4.0,
            )
            candidate = (result or {}).get("commentary")
            if isinstance(candidate, str) and 4 < len(candidate.strip()) <= 220:
                check = verify_numeric_grounding(candidate, ball_facts)
                if check["grounded"]:
                    commentary = candidate.strip()

        if not commentary:
            commentary = _deterministic_commentary(ball, scorecard)

        try:
            async with AsyncSessionLocal() as db:
                await db.execute(
                    update(Ball)
                    .where(Ball.match_id == match_id, Ball.seq == ball["seq"])
                    .values(commentary=commentary)
                )
                await db.commit()
        except Exception as exc:
            logger.warning("Failed to persist commentary for seq=%s: %s", ball["seq"], exc)

        await pubsub_bridge.publish(
            match_id,
            {"type": "commentary", "seq": ball["seq"], "commentary": commentary},
        )


# --- Out-of-scope detector for "Ask the match" (M6b guardrails) ---

_OUT_OF_SCOPE_PATTERNS = [
    r"\b(speed|km/?h|mph|radar|pace speed|fastest ball speed)\b",
    r"\b(drs|hawk.?eye|wagon wheel|pitch map|ultra.?edge|snicko)\b",
    r"\b(weather|rain|temperature|humidity|wind|forecast)\b",
    r"\b(ticket|stadium capacity|crowd|attendance|price|salary|net worth|wife|girlfriend|married|age|birthday)\b",
    r"\b(world cup|ipl \d{4}|career|odi|test match|last year|history|all.?time|who won in \d{4})\b",
    r"\b(debut|previous match|first match|other match|series|tournament|season|captain|coach|umpire)\b",
    r"\b(who will win|predict who|betting|odds|toss)\b",
    r"\b(president|prime minister|stock|bitcoin|recipe|capital of)\b",
]
_OOS_RE = re.compile("|".join(_OUT_OF_SCOPE_PATTERNS), re.IGNORECASE)


def _deterministic_ask(question: str, facts: dict[str, Any]) -> dict[str, Any]:
    q = question.lower().strip()

    if _OOS_RE.search(q):
        return {
            "answer": (
                "I can't answer that because it isn't in the recorded match data. "
                "I can answer questions about the live score, run rate, top scorer, "
                "top wicket-taker, batter/bowler stats, extras, fall of wickets, and recent balls."
            ),
            "refused": True,
            "grounded": True,
            "citations": ["dataCoverage.unavailable"],
            "usedFallback": True,
        }

    if facts["totalBallsRecorded"] == 0:
        return {
            "answer": "No deliveries have been bowled in the current match cycle yet, so there are no stats to report.",
            "refused": True,
            "grounded": True,
            "citations": ["totalBallsRecorded"],
            "usedFallback": True,
        }

    # Top scorer
    if re.search(r"(top|highest|leading|most).*(scorer|runs|batter|batsman)|who.*scoring", q):
        ts = facts.get("topScorer")
        if not ts:
            return {
                "answer": "No batter runs have been recorded yet.",
                "refused": True,
                "grounded": True,
                "citations": ["topScorer"],
                "usedFallback": True,
            }
        return {
            "answer": (
                f"{ts['name']} ({ts['team']}) is the top scorer with {ts['runs']} runs off "
                f"{ts['balls']} balls ({ts['fours']} fours, {ts['sixes']} sixes, SR {ts['strikeRate']})."
            ),
            "refused": False,
            "grounded": True,
            "citations": ["topScorer"],
            "usedFallback": True,
        }

    # Top wicket taker
    if re.search(r"(top|most|leading|highest).*(wicket|bowler)|who.*wickets", q):
        tw = facts.get("topWicketTaker")
        if not tw:
            return {
                "answer": "No wickets have fallen yet in the current match data.",
                "refused": False,
                "grounded": True,
                "citations": ["topWicketTaker"],
                "usedFallback": True,
            }
        return {
            "answer": (
                f"{tw['name']} ({tw['team']}) leads the wicket charts with {tw['wickets']} "
                f"wicket{'s' if tw['wickets'] != 1 else ''} for {tw['runsConceded']} runs in "
                f"{tw['overs']} overs (econ {tw['economy']})."
            ),
            "refused": False,
            "grounded": True,
            "citations": ["topWicketTaker"],
            "usedFallback": True,
        }

    # Best economy
    if re.search(r"econom|tightest|cheapest bowler|best bowler", q):
        be = facts.get("bestEconomy")
        if not be:
            return {
                "answer": "No bowler has completed a full over yet, so best economy isn't available.",
                "refused": True,
                "grounded": True,
                "citations": ["bestEconomy"],
                "usedFallback": True,
            }
        return {
            "answer": (
                f"{be['name']} ({be['team']}) has the best economy at {be['economy']} "
                f"({be['runsConceded']} runs in {be['overs']} overs, {be['wickets']} wickets)."
            ),
            "refused": False,
            "grounded": True,
            "citations": ["bestEconomy"],
            "usedFallback": True,
        }

    # Highest over
    if re.search(r"(biggest|highest|best|expensive).*(over)|most runs in an over", q):
        ho = facts.get("highestOver")
        if ho:
            return {
                "answer": (
                    f"The highest-scoring over so far is Innings {ho['innings']}, Over {ho['over']} "
                    f"with {ho['runs']} runs and {ho['wickets']} wicket{'s' if ho['wickets'] != 1 else ''}."
                ),
                "refused": False,
                "grounded": True,
                "citations": ["highestOver"],
                "usedFallback": True,
            }

    # Extras
    if "extra" in q or "wide" in q or "no ball" in q or "no-ball" in q or "bye" in q:
        parts = []
        for inn in facts["innings"]:
            ex = inn["extras"]
            parts.append(
                f"Innings {inn['innings']} ({inn['battingTeam']}): {ex['total']} extras "
                f"({ex['wides']} wides, {ex['noBalls']} no-balls, {ex['byes']} byes, {ex['legByes']} leg byes)"
            )
        return {
            "answer": ". ".join(parts) + ".",
            "refused": False,
            "grounded": True,
            "citations": ["innings.extras"],
            "usedFallback": True,
        }

    # Specific player lookup
    for inn in facts["innings"]:
        for b in inn["batters"]:
            surname = b["name"].split()[-1].lower()
            if surname in q or b["name"].lower() in q:
                status_txt = f"out ({b['dismissal']})" if b["isOut"] else "not out"
                return {
                    "answer": (
                        f"{b['name']} ({inn['battingTeam']}): {b['runs']} runs off {b['balls']} balls "
                        f"({b['fours']} fours, {b['sixes']} sixes, SR {b['strikeRate']}), {status_txt}."
                    ),
                    "refused": False,
                    "grounded": True,
                    "citations": [f"innings[{inn['innings']}].batters.{b['name']}"],
                    "usedFallback": True,
                }
        for bw in inn["bowlers"]:
            surname = bw["name"].split()[-1].lower()
            if surname in q or bw["name"].lower() in q:
                return {
                    "answer": (
                        f"{bw['name']} ({inn['bowlingTeam']}): {bw['wickets']} wickets for "
                        f"{bw['runsConceded']} runs in {bw['overs']} overs (econ {bw['economy']})."
                    ),
                    "refused": False,
                    "grounded": True,
                    "citations": [f"innings[{inn['innings']}].bowlers.{bw['name']}"],
                    "usedFallback": True,
                }

    # Last 6 balls / recent
    if re.search(r"(last|recent|previous).*(ball|over|deliver)", q):
        items = [
            f"{b['ballLabel']}: {'W' if b['isWicket'] else b['runs']}"
            for b in facts["lastSixBalls"]
        ]
        return {
            "answer": f"Last {len(items)} deliveries: {', '.join(items)}.",
            "refused": False,
            "grounded": True,
            "citations": ["lastSixBalls"],
            "usedFallback": True,
        }

    # Score / run rate / status
    if re.search(r"(score|run rate|crr|target|overs|status|summary|how many runs|wicket)", q):
        if facts["innings"]:
            curr = facts["innings"][-1]
            target_txt = f" Target is {facts['target']}." if facts.get("target") else ""
            res_txt = f" {facts['resultText']}." if facts.get("resultText") else ""
            return {
                "answer": (
                    f"{curr['battingTeam']} are {curr['runs']}/{curr['wickets']} in {curr['overs']} overs "
                    f"(run rate {curr['runRate']}).{target_txt}{res_txt}"
                ),
                "refused": False,
                "grounded": True,
                "citations": ["innings"],
                "usedFallback": True,
            }

    return {
        "answer": (
            "I can only answer questions supported by the stored match data (score, run rate, "
            "top scorer, wickets, player stats, extras, overs, and recent deliveries)."
        ),
        "refused": True,
        "grounded": True,
        "citations": ["dataCoverage"],
        "usedFallback": True,
    }


async def answer_match_question(question: str, facts: dict[str, Any]) -> dict[str, Any]:
    """Grounded Q&A with pre-LLM scope gate, temp=0 JSON prompt, and numeric whitelist check."""
    if _OOS_RE.search(question):
        return _deterministic_ask(question, facts)

    if facts["totalBallsRecorded"] == 0:
        return _deterministic_ask(question, facts)

    if llm_provider.is_configured():
        system_prompt = (
            "You are Krikbuzz Live's factual cricket match assistant.\n"
            "Rules:\n"
            "1. Answer ONLY using facts and numbers verbatim from MATCH_FACTS JSON.\n"
            "2. Perform NO guessing, NO external cricket memory, NO arithmetic.\n"
            "3. If MATCH_FACTS does not contain enough information to answer the question, "
            "set refused=true and politely explain what data is unavailable.\n"
            '4. Return strict JSON: {"answer": "...", "refused": false, "citations": ["key"]}'
        )
        user_prompt = f"MATCH_FACTS:\n{json.dumps(facts)}\n\nQUESTION: {question}"
        try:
            result = await asyncio.wait_for(
                llm_provider.generate_json(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=0.0,
                    timeout=3.0,
                ),
                timeout=3.2,
            )
        except asyncio.TimeoutError:
            result = None
        if result and isinstance(result.get("answer"), str):
            answer = result["answer"].strip()
            refused = bool(result.get("refused", False))
            citations = result.get("citations") if isinstance(result.get("citations"), list) else []
            check = verify_numeric_grounding(answer, facts)
            if check["grounded"]:
                return {
                    "answer": answer,
                    "refused": refused,
                    "grounded": True,
                    "citations": [str(c) for c in citations[:5]],
                    "usedFallback": False,
                }
            logger.warning(
                "Blocked ungrounded LLM answer (invented numbers=%s); falling back.",
                check["ungroundedNumbers"],
            )

    return _deterministic_ask(question, facts)


# --- G2: Innings summary with 3 highlights ---

def _deterministic_innings_summary(scorecard: dict[str, Any]) -> tuple[str, list[str]]:
    batters = sorted(scorecard["batters"], key=lambda b: (-b["runs"], b["balls"]))
    bowlers = sorted(scorecard["bowlers"], key=lambda b: (-b["wickets"], b["economy"]))
    overs = sorted(scorecard["overSummaries"], key=lambda o: -o["runs"])

    summary = (
        f"{scorecard['battingTeam']} finished Innings {scorecard['innings']} at "
        f"{scorecard['runs']}/{scorecard['wickets']} in {scorecard['overs']} overs "
        f"(RR {scorecard['runRate']})."
    )
    highlights: list[str] = []
    if batters:
        top = batters[0]
        highlights.append(
            f"Top knock: {top['name']} scored {top['runs']} off {top['balls']} balls "
            f"({top['fours']}x4, {top['sixes']}x6)."
        )
    if bowlers:
        bw = bowlers[0]
        highlights.append(
            f"Pick of the bowlers: {bw['name']} took {bw['wickets']} wicket(s) "
            f"for {bw['runsConceded']} runs in {bw['overs']} overs."
        )
    if overs:
        ho = overs[0]
        highlights.append(
            f"Momentum over: Over {ho['over']} produced {ho['runs']} runs "
            f"with {ho['wickets']} wicket(s)."
        )
    while len(highlights) < 3:
        highlights.append(
            f"Extras contributed {scorecard['extras']['total']} runs to the total."
        )
    return summary, highlights[:3]


async def generate_and_publish_innings_summary(
    match_id: str,
    cycle: int,
    scorecard: dict[str, Any],
) -> None:
    """G2: Generate 3-highlight grounded innings summary once per (match, cycle, innings)."""
    summary_text: str | None = None
    highlights: list[str] | None = None

    if llm_provider.is_configured():
        system_prompt = (
            "Summarize this completed cricket innings using ONLY the provided JSON stats. "
            "Produce a 1-sentence summary and EXACTLY 3 concise factual highlights. "
            "Do not invent any number or fact not present in the JSON. "
            'Return strict JSON: {"summary": "...", "highlights": ["...", "...", "..."]}'
        )
        result = await llm_provider.generate_json(
            system_prompt=system_prompt,
            user_prompt=json.dumps(scorecard),
            temperature=0.1,
            timeout=6.0,
        )
        if result and isinstance(result.get("summary"), str) and isinstance(result.get("highlights"), list):
            hs = [str(h).strip() for h in result["highlights"][:3] if str(h).strip()]
            combined = result["summary"] + " " + " ".join(hs)
            if len(hs) == 3 and verify_numeric_grounding(combined, scorecard)["grounded"]:
                summary_text = result["summary"].strip()
                highlights = hs

    if not summary_text or not highlights:
        summary_text, highlights = _deterministic_innings_summary(scorecard)

    try:
        async with AsyncSessionLocal() as db:
            stmt = (
                pg_insert(InningsSummary)
                .values(
                    match_id=match_id,
                    cycle=cycle,
                    innings=scorecard["innings"],
                    summary_text=summary_text,
                    highlights=highlights,
                    stats_snapshot={
                        "runs": scorecard["runs"],
                        "wickets": scorecard["wickets"],
                        "overs": scorecard["overs"],
                        "runRate": scorecard["runRate"],
                    },
                )
                .on_conflict_do_nothing(constraint="uq_innings_summary")
            )
            res = await db.execute(stmt)
            await db.commit()
            if res.rowcount == 0:
                return
    except Exception as exc:
        logger.warning("Could not save innings summary: %s", exc)
        return

    await pubsub_bridge.publish(
        match_id,
        {
            "type": "innings_summary",
            "cycle": cycle,
            "innings": scorecard["innings"],
            "summary": summary_text,
            "highlights": highlights,
        },
    )
