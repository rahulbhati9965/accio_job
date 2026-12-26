"""
50-client real-time WebSocket fan-out (< 1s SLA) + reconnect-replay benchmark.
Run: python tests/load_ws.py
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import time
import httpx
import websockets

API_BASE = os.getenv("API_BASE", "http://localhost:8000")
WS_BASE = API_BASE.replace("http://", "ws://").replace("https://", "wss://")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@krikbuzz.live")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@12345")
NUM_CLIENTS = int(os.getenv("NUM_CLIENTS", "50"))


async def main() -> None:
    async with httpx.AsyncClient(base_url=API_BASE) as client:
        r_adm = await client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
        r_adm.raise_for_status()
        admin_headers = {"Authorization": f"Bearer {r_adm.json()['token']}"}

        await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "pause"})
        try:
            r_balls = await client.get("/api/matches/demo/balls?since=0")
            balls = r_balls.json()["balls"]
            start_seq = balls[-1]["seq"] if balls else 0

            ready_events = [asyncio.Event() for _ in range(NUM_CLIENTS)]
            latencies_ms: list[float] = []
            received_seqs: dict[int, int] = {}
            trigger_time = {"t": 0.0}
            target_seq = start_seq + 1

            async def worker(idx: int) -> None:
                url = f"{WS_BASE}/ws?matchId=demo&since={start_seq}"
                async with websockets.connect(url) as ws:
                    while True:
                        msg = json.loads(await ws.recv())
                        if msg.get("type") == "replay_complete":
                            ready_events[idx].set()
                            break
                    while True:
                        msg = json.loads(await ws.recv())
                        if msg.get("type") == "ball" and msg.get("seq") == target_seq:
                            latencies_ms.append((time.perf_counter() - trigger_time["t"]) * 1000.0)
                            received_seqs[idx] = msg["seq"]
                            break

            tasks = [asyncio.create_task(worker(i)) for i in range(NUM_CLIENTS)]
            await asyncio.wait_for(asyncio.gather(*(e.wait() for e in ready_events)), timeout=15.0)
            print(f"[OK] {NUM_CLIENTS}/{NUM_CLIENTS} clients connected and synced at seq={start_seq}")

            trigger_time["t"] = time.perf_counter()
            r_sim = await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "ball"})
            r_sim.raise_for_status()
            actual_seq = r_sim.json()["balls"][0]["seq"]
            assert actual_seq == target_seq, f"Expected seq={target_seq}, got {actual_seq}"

            await asyncio.wait_for(asyncio.gather(*tasks), timeout=10.0)
            assert len(received_seqs) == NUM_CLIENTS

            latencies_ms.sort()
            p50 = statistics.median(latencies_ms)
            p95 = latencies_ms[int(len(latencies_ms) * 0.95) - 1]
            pmax = latencies_ms[-1]
            print(
                f"[PASS] Delivered seq={actual_seq} to {NUM_CLIENTS}/{NUM_CLIENTS} clients | "
                f"p50={p50:.1f}ms p95={p95:.1f}ms max={pmax:.1f}ms"
            )
            assert pmax < 1000.0, f"SLA breached! max latency {pmax:.1f}ms >= 1000ms"

            # Reconnect replay verification (miss 3 balls while disconnected)
            for _ in range(3):
                await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "ball"})
            replayed = []
            async with websockets.connect(f"{WS_BASE}/ws?matchId=demo&since={actual_seq}") as ws:
                while True:
                    msg = json.loads(await ws.recv())
                    if msg.get("type") == "ball":
                        replayed.append(msg["seq"])
                    if msg.get("type") == "replay_complete":
                        break
            expected = [actual_seq + 1, actual_seq + 2, actual_seq + 3]
            assert replayed == expected, f"Replay mismatch: got {replayed}, expected {expected}"
            print(f"[PASS] Reconnect replay delivered exact missed balls: {replayed}")
        finally:
            await client.post("/api/matches/demo/simulate", headers=admin_headers, json={"action": "resume"})


if __name__ == "__main__":
    asyncio.run(main())
