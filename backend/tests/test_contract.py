"""
End-to-end contract test suite against a running Krikbuzz Live API instance.
Run: API_BASE=http://localhost:8000 pytest tests/test_contract.py
"""
from __future__ import annotations

import json
import os
import time
import uuid
import httpx
import pytest
import websockets

API_BASE = os.getenv("API_BASE", "http://localhost:8000")
WS_BASE = API_BASE.replace("http://", "ws://").replace("https://", "wss://")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@krikbuzz.live")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@12345")


def _unique_email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@test.krikbuzz.live"


async def test_health_contract():
    async with httpx.AsyncClient(base_url=API_BASE) as client:
        r = await client.get("/api/health")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}


async def test_auth_roles_and_admin_guard():
    async with httpx.AsyncClient(base_url=API_BASE) as client:
        email = _unique_email("fan")
        r = await client.post(
            "/api/auth/signup",
            json={"email": email, "password": "Password123!", "name": "Test Fan", "role": "admin"},
        )
        assert r.status_code == 201
        data = r.json()
        assert "token" in data
        assert data["user"]["role"] == "fan"  # Server enforces fan role
        fan_token = data["token"]

        # Login works
        r2 = await client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
        assert r2.status_code == 200
        assert r2.json()["user"]["email"] == email

        # Simulate is forbidden for fan & 401 for anonymous
        r_anon = await client.post("/api/matches/demo/simulate", json={"action": "ball"})
        assert r_anon.status_code == 401

        r_fan = await client.post(
            "/api/matches/demo/simulate",
            headers={"Authorization": f"Bearer {fan_token}"},
            json={"action": "ball"},
        )
        assert r_fan.status_code == 403

        # Admin can login and simulate
        r_adm = await client.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r_adm.status_code == 200
        admin_token = r_adm.json()["token"]
        assert r_adm.json()["user"]["role"] == "admin"

        r_sim = await client.post(
            "/api/matches/demo/simulate",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"action": "ball"},
        )
        assert r_sim.status_code == 200
        assert r_sim.json()["count"] == 1


async def test_matches_replay_and_ws_contract():
    async with httpx.AsyncClient(base_url=API_BASE) as client:
        r_adm = await client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
        admin_headers = {"Authorization": f"Bearer {r_adm.json()['token']}"}

        await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "pause"})
        try:
            r_matches = await client.get("/api/matches")
            assert r_matches.status_code == 200
            ids = [m["id"] for m in r_matches.json()["matches"]]
            assert "demo" in ids

            r_balls = await client.get("/api/matches/demo/balls?since=0")
            assert r_balls.status_code == 200
            existing = r_balls.json()["balls"]
            last_seq = existing[-1]["seq"] if existing else 0

            # Inject 3 balls while disconnected
            for _ in range(3):
                await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "ball"})

            # Connect WS with since=last_seq and verify ordered replay
            ws_url = f"{WS_BASE}/ws?matchId=demo&since={last_seq}"
            received = []
            async with websockets.connect(ws_url) as ws:
                while True:
                    raw = await ws.recv()
                    msg = json.loads(raw)
                    if msg.get("type") == "ball":
                        received.append(msg["seq"])
                    if msg.get("type") == "replay_complete":
                        break
            assert received == [last_seq + 1, last_seq + 2, last_seq + 3]
        finally:
            await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "resume"})


async def test_predictions_locking_scoring_and_no_duplicates():
    async with httpx.AsyncClient(base_url=API_BASE) as client:
        r_adm = await client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
        admin_headers = {"Authorization": f"Bearer {r_adm.json()['token']}"}

        r_fan = await client.post(
            "/api/auth/signup",
            json={"email": _unique_email("pred"), "password": "Password123!", "name": "Predictor Fan"},
        )
        fan_headers = {"Authorization": f"Bearer {r_fan.json()['token']}"}

        await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "pause"})
        try:
            await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "reset"})

            # Valid prediction for Over 1 before it starts
            r_p = await client.post(
                "/api/matches/demo/predictions",
                headers=fan_headers,
                json={"innings": 1, "over": 1, "bucket": "6-10"},
            )
            assert r_p.status_code == 201

            # Duplicate prediction rejected (409)
            r_dup = await client.post(
                "/api/matches/demo/predictions",
                headers=fan_headers,
                json={"innings": 1, "over": 1, "bucket": "0-5"},
            )
            assert r_dup.status_code == 409

            # Bowl 6 legal balls scoring 1 run each (total = 6 -> exact match '6-10' -> 10 pts)
            for _ in range(6):
                await client.post(
                    "/api/matches/demo/simulate",
                    headers=admin_headers,
                    json={"action": "ball", "ball": {"runsBatter": 1, "extrasRuns": 0, "isWicket": False}},
                )

            # Late prediction for Over 1 rejected (409)
            r_late = await client.post(
                "/api/matches/demo/predictions",
                headers=fan_headers,
                json={"innings": 1, "over": 1, "bucket": "0-5"},
            )
            assert r_late.status_code == 409

            # Leaderboard reflects exact 10 points
            r_lb = await client.get("/api/matches/demo/leaderboard")
            assert r_lb.status_code == 200
            entries = r_lb.json()["leaderboard"]
            mine = next(e for e in entries if e["userId"] == r_fan.json()["user"]["id"])
            assert mine["points"] == 10
            assert mine["exactHits"] == 1
        finally:
            await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "resume"})


async def test_chat_rate_limit_and_moderation():
    async with httpx.AsyncClient(base_url=API_BASE) as client:
        r_mod_user = await client.post(
            "/api/auth/signup",
            json={"email": _unique_email("mod"), "password": "Password123!", "name": "Mod Tester"},
        )
        mod_headers = {"Authorization": f"Bearer {r_mod_user.json()['token']}"}

        # Abusive message blocked with HTTP 422 and never persisted
        r_bad = await client.post(
            "/api/matches/demo/chat",
            headers=mod_headers,
            json={"text": "You are a complete idiot and moron!"},
        )
        assert r_bad.status_code == 422

        r_hist = await client.get("/api/matches/demo/chat?limit=50")
        assert all("complete idiot" not in m["text"] for m in r_hist.json()["messages"])

        # Fresh user sends 5 valid messages quickly -> all 201, 6th -> 429
        r_fan = await client.post(
            "/api/auth/signup",
            json={"email": _unique_email("chat"), "password": "Password123!", "name": "Chatter"},
        )
        headers = {"Authorization": f"Bearer {r_fan.json()['token']}"}

        statuses = []
        for i in range(6):
            r = await client.post(
                "/api/matches/demo/chat",
                headers=headers,
                json={"text": f"Great match ball {i}!"},
            )
            statuses.append(r.status_code)
        assert statuses[:5] == [201, 201, 201, 201, 201]
        assert statuses[5] == 429


async def test_ask_grounded_and_refusal():
    async with httpx.AsyncClient(base_url=API_BASE, timeout=15.0) as client:
        r_fan = await client.post(
            "/api/auth/signup",
            json={"email": _unique_email("ask"), "password": "Password123!", "name": "Curious Fan"},
        )
        headers = {"Authorization": f"Bearer {r_fan.json()['token']}"}

        # Out-of-scope question must be refused
        r_oos = await client.post(
            "/api/matches/demo/ask",
            headers=headers,
            json={"question": "What was the fastest ball speed in km/h and who won the 2011 World Cup?"},
        )
        assert r_oos.status_code == 200
        assert r_oos.json()["refused"] is True
        assert "answer" in r_oos.json()

        # In-scope question returns grounded answer
        r_ok = await client.post(
            "/api/matches/demo/ask",
            headers=headers,
            json={"question": "Who is the top scorer?"},
        )
        assert r_ok.status_code == 200
        assert len(r_ok.json()["answer"]) > 5
