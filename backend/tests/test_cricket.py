from app.core.cricket import (
    build_match_facts_snapshot,
    calc_run_rate,
    compute_innings_scorecard,
    compute_next_predictable_over,
    format_overs,
    get_prediction_bucket,
    is_bowler_wicket,
    is_legal_delivery,
    score_prediction,
    verify_numeric_grounding,
)


def _ball(seq: int, **overrides):
    extra_type = overrides.get("extraType")
    runs_batter = overrides.get("runsBatter", 0)
    extras_runs = overrides.get("extrasRuns", 0)
    return {
        "seq": seq,
        "cycle": overrides.get("cycle", 1),
        "innings": overrides.get("innings", 1),
        "over": overrides.get("over", 1),
        "legalBallInOver": overrides.get("legalBallInOver", 1),
        "ballLabel": overrides.get("ballLabel", "0.1"),
        "isLegal": overrides.get("isLegal", is_legal_delivery(extra_type)),
        "batter": overrides.get("batter", "V. Kohli"),
        "nonStriker": overrides.get("nonStriker", "R. Sharma"),
        "bowler": overrides.get("bowler", "P. Cummins"),
        "runsBatter": runs_batter,
        "extrasRuns": extras_runs,
        "extraType": extra_type,
        "totalRuns": overrides.get("totalRuns", runs_batter + extras_runs),
        "isWicket": overrides.get("isWicket", False),
        "wicketType": overrides.get("wicketType"),
        "dismissedBatter": overrides.get("dismissedBatter"),
        "commentary": None,
        "createdAt": "2026-12-27T00:00:00+00:00",
    }


def test_legal_deliveries_and_overs():
    assert is_legal_delivery(None) is True
    assert is_legal_delivery("bye") is True
    assert is_legal_delivery("leg_bye") is True
    assert is_legal_delivery("wide") is False
    assert is_legal_delivery("no_ball") is False

    assert format_overs(0) == "0.0"
    assert format_overs(6) == "1.0"
    assert format_overs(14) == "2.2"
    assert calc_run_rate(18, 12) == 9.0
    assert calc_run_rate(5, 0) == 0.0


def test_bowler_wicket_attribution():
    assert is_bowler_wicket("bowled") is True
    assert is_bowler_wicket("caught") is True
    assert is_bowler_wicket("lbw") is True
    assert is_bowler_wicket("stumped") is True
    assert is_bowler_wicket("hit_wicket") is True
    assert is_bowler_wicket("run_out") is False
    assert is_bowler_wicket(None) is False


def test_prediction_buckets_and_scoring():
    assert get_prediction_bucket(0) == "0-5"
    assert get_prediction_bucket(5) == "0-5"
    assert get_prediction_bucket(6) == "6-10"
    assert get_prediction_bucket(10) == "6-10"
    assert get_prediction_bucket(11) == "11+"

    assert score_prediction("0-5", 3) == {"actualBucket": "0-5", "points": 10, "outcome": "exact"}
    assert score_prediction("0-5", 8) == {"actualBucket": "6-10", "points": 3, "outcome": "adjacent"}
    assert score_prediction("11+", 9) == {"actualBucket": "6-10", "points": 3, "outcome": "adjacent"}
    assert score_prediction("0-5", 15) == {"actualBucket": "11+", "points": 0, "outcome": "miss"}
    assert score_prediction("11+", 2) == {"actualBucket": "0-5", "points": 0, "outcome": "miss"}


def test_scorecard_with_extras_and_run_out():
    balls = [
        _ball(1, legalBallInOver=1, runsBatter=4),
        _ball(2, legalBallInOver=1, extraType="wide", extrasRuns=1),
        _ball(3, legalBallInOver=1, extraType="no_ball", extrasRuns=1, runsBatter=6),
        _ball(4, legalBallInOver=2, extraType="bye", extrasRuns=2),
        _ball(5, legalBallInOver=3, isWicket=True, wicketType="run_out", dismissedBatter="R. Sharma"),
        _ball(6, legalBallInOver=4, batter="S. Yadav", isWicket=True, wicketType="caught", dismissedBatter="S. Yadav"),
    ]
    sc = compute_innings_scorecard(
        innings=1,
        batting_team="India",
        bowling_team="Australia",
        balls=balls,
        overs_per_innings=5,
        target=None,
    )
    assert sc["runs"] == 14
    assert sc["wickets"] == 2
    assert sc["legalBalls"] == 4
    assert sc["overs"] == "0.4"
    assert sc["runRate"] == 21.0
    assert sc["extras"] == {"wides": 1, "noBalls": 1, "byes": 2, "legByes": 0, "total": 4}
    assert sc["bowlers"][0]["wickets"] == 1
    assert sc["bowlers"][0]["runsConceded"] == 12
    kohli = next(b for b in sc["batters"] if b["name"] == "V. Kohli")
    assert kohli["runs"] == 10
    assert kohli["balls"] == 4
    assert kohli["fours"] == 1
    assert kohli["sixes"] == 1


def test_next_predictable_over_lock():
    balls = [_ball(1, innings=1, over=1, legalBallInOver=1)]
    nxt = compute_next_predictable_over(
        status="live",
        current_innings=1,
        overs_per_innings=5,
        balls=balls,
    )
    assert nxt == {"innings": 1, "over": 2, "isOpen": True, "reason": None}


def test_numeric_grounding_verifier():
    balls = [_ball(1, runsBatter=4), _ball(2, runsBatter=6)]
    sc = compute_innings_scorecard(
        innings=1,
        batting_team="India",
        bowling_team="Australia",
        balls=balls,
        overs_per_innings=5,
        target=None,
    )
    facts = build_match_facts_snapshot(
        match_title="Demo",
        team_a="India",
        team_b="Australia",
        status="live",
        cycle=1,
        overs_per_innings=5,
        current_innings=1,
        target=None,
        result_text=None,
        innings_scorecards=[sc],
        all_cycle_balls=balls,
    )
    assert verify_numeric_grounding("V. Kohli leads with 10 runs off 2 balls.", facts)["grounded"] is True
    bad = verify_numeric_grounding("V. Kohli scored 84 runs with a 148.5 km/h shot.", facts)
    assert bad["grounded"] is False
    assert "84" in bad["ungroundedNumbers"]
    assert "148.5" in bad["ungroundedNumbers"]
