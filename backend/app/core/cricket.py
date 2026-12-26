from __future__ import annotations

import re
from typing import Any

PREDICTION_BUCKETS = ("0-5", "6-10", "11+")
_BUCKET_INDEX = {"0-5": 0, "6-10": 1, "11+": 2}

BOWLER_WICKET_TYPES = {"bowled", "caught", "lbw", "stumped", "hit_wicket"}


def is_legal_delivery(extra_type: str | None) -> bool:
    return extra_type not in ("wide", "no_ball")


def is_bowler_wicket(wicket_type: str | None) -> bool:
    return wicket_type in BOWLER_WICKET_TYPES


def round2(value: float) -> float:
    return round(value, 2)


def format_overs(legal_balls: int) -> str:
    safe = max(0, int(legal_balls))
    return f"{safe // 6}.{safe % 6}"


def calc_run_rate(runs: int, legal_balls: int) -> float:
    if legal_balls <= 0:
        return 0.0
    return round2(runs / (legal_balls / 6.0))


def calc_strike_rate(runs: int, balls: int) -> float:
    if balls <= 0:
        return 0.0
    return round2((runs / balls) * 100.0)


def format_ball_label(
    over_one_indexed: int,
    legal_ball_in_over: int,
    extra_type: str | None,
) -> str:
    base_over = max(0, over_one_indexed - 1)
    display = f"{base_over}.{legal_ball_in_over}"
    if extra_type == "wide":
        return f"{display} (Wd)"
    if extra_type == "no_ball":
        return f"{display} (Nb)"
    return display


def get_short_ball_chip(ball: dict[str, Any]) -> str:
    if ball.get("isWicket"):
        return "W"
    extra = ball.get("extraType")
    total = int(ball.get("totalRuns", 0))
    runs_batter = int(ball.get("runsBatter", 0))
    if extra == "wide":
        return f"{total}Wd" if total > 1 else "Wd"
    if extra == "no_ball":
        return f"{total}Nb" if total > 1 else "Nb"
    if extra == "bye":
        return f"{total}B"
    if extra == "leg_bye":
        return f"{total}Lb"
    return "•" if runs_batter == 0 else str(runs_batter)


def get_prediction_bucket(runs_in_over: int) -> str:
    if runs_in_over <= 5:
        return "0-5"
    if runs_in_over <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted: str, actual_runs: int) -> dict[str, Any]:
    actual_bucket = get_prediction_bucket(actual_runs)
    diff = abs(_BUCKET_INDEX[predicted] - _BUCKET_INDEX[actual_bucket])
    if diff == 0:
        return {"actualBucket": actual_bucket, "points": 10, "outcome": "exact"}
    if diff == 1:
        return {"actualBucket": actual_bucket, "points": 3, "outcome": "adjacent"}
    return {"actualBucket": actual_bucket, "points": 0, "outcome": "miss"}


def compute_innings_scorecard(
    *,
    innings: int,
    batting_team: str,
    bowling_team: str,
    balls: list[dict[str, Any]],
    overs_per_innings: int,
    target: int | None,
) -> dict[str, Any]:
    filtered = sorted(
        (b for b in balls if b["innings"] == innings),
        key=lambda x: x["seq"],
    )

    runs = 0
    wickets = 0
    legal_balls = 0
    extras = {"wides": 0, "noBalls": 0, "byes": 0, "legByes": 0, "total": 0}

    batters: dict[str, dict[str, Any]] = {}
    bowlers: dict[str, dict[str, Any]] = {}
    overs_map: dict[int, dict[str, Any]] = {}
    fall_of_wickets: list[dict[str, Any]] = []

    def ensure_batter(name: str) -> dict[str, Any]:
        if name not in batters:
            batters[name] = {
                "name": name,
                "runs": 0,
                "balls": 0,
                "fours": 0,
                "sixes": 0,
                "strikeRate": 0.0,
                "isOut": False,
                "dismissal": None,
                "isOnStrike": False,
            }
        return batters[name]

    def ensure_bowler(name: str) -> dict[str, Any]:
        if name not in bowlers:
            bowlers[name] = {
                "name": name,
                "legalBalls": 0,
                "overs": "0.0",
                "runsConceded": 0,
                "wickets": 0,
                "economy": 0.0,
            }
        return bowlers[name]

    last_ball: dict[str, Any] | None = None

    for ball in filtered:
        last_ball = ball
        runs += ball["totalRuns"]
        if ball["isLegal"]:
            legal_balls += 1

        extra_type = ball["extraType"]
        extra_runs = ball["extrasRuns"]
        if extra_type == "wide":
            extras["wides"] += extra_runs
        elif extra_type == "no_ball":
            extras["noBalls"] += extra_runs
        elif extra_type == "bye":
            extras["byes"] += extra_runs
        elif extra_type == "leg_bye":
            extras["legByes"] += extra_runs
        extras["total"] += extra_runs

        batter = ensure_batter(ball["batter"])
        ensure_batter(ball["nonStriker"])
        if extra_type != "wide":
            batter["balls"] += 1
        batter["runs"] += ball["runsBatter"]
        if ball["runsBatter"] == 4:
            batter["fours"] += 1
        if ball["runsBatter"] == 6:
            batter["sixes"] += 1
        batter["strikeRate"] = calc_strike_rate(batter["runs"], batter["balls"])

        bowler = ensure_bowler(ball["bowler"])
        if ball["isLegal"]:
            bowler["legalBalls"] += 1
        penalty = extra_runs if extra_type in ("wide", "no_ball") else 0
        bowler["runsConceded"] += ball["runsBatter"] + penalty
        if ball["isWicket"] and is_bowler_wicket(ball["wicketType"]):
            bowler["wickets"] += 1
        bowler["overs"] = format_overs(bowler["legalBalls"])
        bowler["economy"] = calc_run_rate(bowler["runsConceded"], bowler["legalBalls"])

        ov_num = ball["over"]
        if ov_num not in overs_map:
            overs_map[ov_num] = {
                "innings": innings,
                "over": ov_num,
                "runs": 0,
                "wickets": 0,
                "legalBalls": 0,
                "isComplete": False,
                "balls": [],
            }
        ov = overs_map[ov_num]
        ov["runs"] += ball["totalRuns"]
        if ball["isWicket"]:
            ov["wickets"] += 1
        if ball["isLegal"]:
            ov["legalBalls"] += 1
        ov["isComplete"] = ov["legalBalls"] >= 6
        ov["balls"].append(get_short_ball_chip(ball))

        if ball["isWicket"]:
            wickets += 1
            out_name = ball.get("dismissedBatter") or ball["batter"]
            out_batter = ensure_batter(out_name)
            out_batter["isOut"] = True
            wt = ball.get("wicketType")
            if wt:
                suffix = f" b {ball['bowler']}" if is_bowler_wicket(wt) else ""
                out_batter["dismissal"] = f"{wt.replace('_', ' ')}{suffix}"
            else:
                out_batter["dismissal"] = "out"

            fall_of_wickets.append(
                {
                    "wicketNumber": wickets,
                    "score": runs,
                    "overs": format_overs(legal_balls),
                    "batter": out_name,
                    "wicketType": wt,
                    "bowler": ball["bowler"],
                }
            )

    max_legal_balls = overs_per_innings * 6
    chased_down = target is not None and runs >= target
    is_complete = wickets >= 10 or legal_balls >= max_legal_balls or chased_down

    current_striker: str | None = None
    current_non_striker: str | None = None
    current_bowler: str | None = None
    if last_ball and not is_complete:
        current_striker = last_ball["batter"]
        current_non_striker = last_ball["nonStriker"]
        current_bowler = last_ball["bowler"]
        run_swap = (last_ball["totalRuns"] % 2) == 1
        over_swap = last_ball["isLegal"] and last_ball["legalBallInOver"] == 6
        if run_swap != over_swap:
            current_striker, current_non_striker = current_non_striker, current_striker
        if current_striker in batters and not batters[current_striker]["isOut"]:
            batters[current_striker]["isOnStrike"] = True

    remaining_balls = max(0, max_legal_balls - legal_balls)
    required_runs = max(0, target - runs) if target is not None else None
    required_run_rate = (
        calc_run_rate(required_runs, remaining_balls)
        if target is not None and required_runs is not None and remaining_balls > 0 and not is_complete
        else None
    )

    last_six = [
        {
            "seq": b["seq"],
            "label": get_short_ball_chip(b),
            "totalRuns": b["totalRuns"],
            "isWicket": b["isWicket"],
            "extraType": b["extraType"],
            "runsBatter": b["runsBatter"],
        }
        for b in filtered[-6:]
    ]

    return {
        "innings": innings,
        "battingTeam": batting_team,
        "bowlingTeam": bowling_team,
        "runs": runs,
        "wickets": wickets,
        "legalBalls": legal_balls,
        "overs": format_overs(legal_balls),
        "runRate": calc_run_rate(runs, legal_balls),
        "target": target,
        "requiredRuns": required_runs,
        "requiredRunRate": required_run_rate,
        "extras": extras,
        "batters": list(batters.values()),
        "bowlers": list(bowlers.values()),
        "fallOfWickets": fall_of_wickets,
        "overSummaries": [overs_map[k] for k in sorted(overs_map.keys())],
        "lastSixBalls": last_six,
        "currentStriker": current_striker,
        "currentNonStriker": current_non_striker,
        "currentBowler": current_bowler,
        "isComplete": is_complete,
    }


def compute_result_text(
    team_a: str,
    team_b: str,
    innings_1: dict[str, Any] | None,
    innings_2: dict[str, Any] | None,
) -> str | None:
    if not innings_1 or not innings_2 or not innings_2["isComplete"]:
        return None
    if innings_2["runs"] > innings_1["runs"]:
        wickets_left = max(0, 10 - innings_2["wickets"])
        noun = "wicket" if wickets_left == 1 else "wickets"
        return f"{team_b} won by {wickets_left} {noun}"
    if innings_1["runs"] > innings_2["runs"]:
        margin = innings_1["runs"] - innings_2["runs"]
        noun = "run" if margin == 1 else "runs"
        return f"{team_a} won by {margin} {noun}"
    return "Match tied"


def compute_next_predictable_over(
    *,
    status: str,
    current_innings: int,
    overs_per_innings: int,
    balls: list[dict[str, Any]],
) -> dict[str, Any]:
    if status == "completed":
        return {
            "innings": current_innings,
            "over": overs_per_innings,
            "isOpen": False,
            "reason": "Match completed. Next match starting soon.",
        }

    started_overs: set[int] = set()
    legal_by_over: dict[int, int] = {}
    for b in balls:
        if b["innings"] != current_innings:
            continue
        started_overs.add(b["over"])
        if b["isLegal"]:
            legal_by_over[b["over"]] = legal_by_over.get(b["over"], 0) + 1

    for ov in range(1, overs_per_innings + 1):
        if ov not in started_overs:
            return {"innings": current_innings, "over": ov, "isOpen": True, "reason": None}
        if legal_by_over.get(ov, 0) < 6:
            if ov + 1 <= overs_per_innings and (ov + 1) not in started_overs:
                return {"innings": current_innings, "over": ov + 1, "isOpen": True, "reason": None}
            return {
                "innings": current_innings,
                "over": ov,
                "isOpen": False,
                "reason": f"Over {ov} already in progress",
            }

    return {
        "innings": current_innings,
        "over": overs_per_innings,
        "isOpen": False,
        "reason": "All overs started for this innings",
    }


def build_match_facts_snapshot(
    *,
    match_title: str,
    team_a: str,
    team_b: str,
    status: str,
    cycle: int,
    overs_per_innings: int,
    current_innings: int,
    target: int | None,
    result_text: str | None,
    innings_scorecards: list[dict[str, Any]],
    all_cycle_balls: list[dict[str, Any]],
) -> dict[str, Any]:
    top_scorer: dict[str, Any] | None = None
    top_wicket_taker: dict[str, Any] | None = None
    best_economy: dict[str, Any] | None = None
    highest_over: dict[str, Any] | None = None

    for sc in innings_scorecards:
        for b in sc["batters"]:
            if top_scorer is None or (b["runs"], b["strikeRate"]) > (
                top_scorer["runs"],
                top_scorer["strikeRate"],
            ):
                top_scorer = {
                    "name": b["name"],
                    "runs": b["runs"],
                    "balls": b["balls"],
                    "fours": b["fours"],
                    "sixes": b["sixes"],
                    "strikeRate": b["strikeRate"],
                    "team": sc["battingTeam"],
                }
        for bw in sc["bowlers"]:
            if bw["wickets"] > 0 and (
                top_wicket_taker is None
                or (bw["wickets"], -bw["runsConceded"])
                > (top_wicket_taker["wickets"], -top_wicket_taker["runsConceded"])
            ):
                top_wicket_taker = {
                    "name": bw["name"],
                    "wickets": bw["wickets"],
                    "runsConceded": bw["runsConceded"],
                    "overs": bw["overs"],
                    "economy": bw["economy"],
                    "team": sc["bowlingTeam"],
                }
            if bw["legalBalls"] >= 6 and (
                best_economy is None
                or (bw["economy"], -bw["wickets"])
                < (best_economy["economy"], -best_economy["wickets"])
            ):
                best_economy = {
                    "name": bw["name"],
                    "economy": bw["economy"],
                    "overs": bw["overs"],
                    "runsConceded": bw["runsConceded"],
                    "wickets": bw["wickets"],
                    "team": sc["bowlingTeam"],
                }
        for ov in sc["overSummaries"]:
            if highest_over is None or ov["runs"] > highest_over["runs"]:
                highest_over = {
                    "innings": ov["innings"],
                    "over": ov["over"],
                    "runs": ov["runs"],
                    "wickets": ov["wickets"],
                }

    return {
        "matchTitle": match_title,
        "teams": [team_a, team_b],
        "status": status,
        "cycle": cycle,
        "oversPerInnings": overs_per_innings,
        "currentInnings": current_innings,
        "target": target,
        "resultText": result_text,
        "innings": [
            {
                "innings": sc["innings"],
                "battingTeam": sc["battingTeam"],
                "bowlingTeam": sc["bowlingTeam"],
                "runs": sc["runs"],
                "wickets": sc["wickets"],
                "overs": sc["overs"],
                "runRate": sc["runRate"],
                "extras": sc["extras"],
                "batters": sc["batters"],
                "bowlers": sc["bowlers"],
                "fallOfWickets": sc["fallOfWickets"],
                "overSummaries": sc["overSummaries"],
            }
            for sc in innings_scorecards
        ],
        "topScorer": top_scorer,
        "topWicketTaker": top_wicket_taker,
        "bestEconomy": best_economy,
        "highestOver": highest_over,
        "lastSixBalls": [
            {
                "ballLabel": b["ballLabel"],
                "batter": b["batter"],
                "bowler": b["bowler"],
                "runs": b["totalRuns"],
                "isWicket": b["isWicket"],
                "extraType": b["extraType"],
            }
            for b in all_cycle_balls[-6:]
        ],
        "totalBallsRecorded": len(all_cycle_balls),
        "dataCoverage": {
            "available": [
                "live score, wickets, overs, run rate, target",
                "batter runs, balls, fours, sixes, strike rate, dismissals",
                "bowler overs, runs conceded, wickets, economy",
                "over-by-over runs, extras breakdown, fall of wickets",
                "last 6 deliveries",
            ],
            "unavailable": [
                "ball speed / radar data",
                "DRS / hawk-eye / wagon wheel / pitch map",
                "weather, stadium attendance, ticket prices",
                "historical career stats or other matches",
                "future outcome predictions",
                "player personal life or off-field trivia",
            ],
        },
    }


_NUM_RE = re.compile(r"\b\d+(?:\.\d+)?\b")


def extract_numbers(text: str) -> list[str]:
    return _NUM_RE.findall(text)


def collect_numeric_whitelist(obj: Any) -> set[str]:
    allowed: set[str] = set()

    def visit(val: Any) -> None:
        if isinstance(val, bool):
            return
        if isinstance(val, (int, float)):
            allowed.add(str(val))
            allowed.add(f"{float(val):.2f}")
            allowed.add(f"{float(val):.1f}")
            allowed.add(str(int(round(val))))
        elif isinstance(val, str):
            for num in extract_numbers(val):
                allowed.add(num)
                try:
                    f = float(num)
                    allowed.add(str(int(f)) if f.is_integer() else str(f))
                except ValueError:
                    pass
        elif isinstance(val, (list, tuple)):
            for item in val:
                visit(item)
        elif isinstance(val, dict):
            for v in val.values():
                visit(v)

    visit(obj)
    return allowed


def verify_numeric_grounding(answer: str, facts: Any) -> dict[str, Any]:
    whitelist = collect_numeric_whitelist(facts)
    whitelist.update({"0", "1", "2", "3", "4", "6"})
    ungrounded: list[str] = []
    for token in extract_numbers(answer):
        try:
            f = float(token)
            norm = str(int(f)) if f.is_integer() else str(f)
        except ValueError:
            norm = token
        if token not in whitelist and norm not in whitelist:
            ungrounded.append(token)
    return {"grounded": len(ungrounded) == 0, "ungroundedNumbers": ungrounded}
