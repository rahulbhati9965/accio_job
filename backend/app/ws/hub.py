from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any
from fastapi import WebSocket

logger = logging.getLogger(__name__)


@dataclass(eq=False)
class ClientConnection:
    websocket: WebSocket
    match_id: str
    state: str = "replaying"  # "replaying" | "live"
    last_sent_seq: int = 0
    live_buffer: list[tuple[int | None, str]] = field(default_factory=list)
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class WebSocketHub:
    """
    Manages WebSocket rooms with:
    - Buffer-and-merge gap-free reconnect replay (zero missed or duplicated balls)
    - Pre-serialized JSON fan-out (serialize once per event per instance)
    - Per-connection send timeout so one slow client never stalls others
    """

    def __init__(self) -> None:
        self._rooms: dict[str, set[ClientConnection]] = {}

    def room_size(self, match_id: str) -> int:
        return len(self._rooms.get(match_id, ()))

    def total_connections(self) -> int:
        return sum(len(s) for s in self._rooms.values())

    def register_replaying(self, websocket: WebSocket, match_id: str, since_seq: int) -> ClientConnection:
        conn = ClientConnection(
            websocket=websocket,
            match_id=match_id,
            state="replaying",
            last_sent_seq=since_seq,
        )
        self._rooms.setdefault(match_id, set()).add(conn)
        return conn

    def unregister(self, conn: ClientConnection) -> None:
        room = self._rooms.get(conn.match_id)
        if room:
            room.discard(conn)
            if not room:
                self._rooms.pop(conn.match_id, None)

    async def complete_replay(self, conn: ClientConnection, replayed_balls: list[dict[str, Any]]) -> None:
        """
        Send every missed ball in ascending seq order, then drain any live events
        buffered concurrently while the DB query ran, deduplicating seq <= last_sent_seq.
        """
        for ball in replayed_balls:
            seq = int(ball["seq"])
            if seq <= conn.last_sent_seq:
                continue
            await self._safe_send(conn, json.dumps(ball, separators=(",", ":"), default=str))
            conn.last_sent_seq = seq

        # Drain concurrent live buffer atomically relative to broadcast()
        pending = list(conn.live_buffer)
        conn.live_buffer.clear()

        # Sort any ball events by seq while preserving order of non-ball events
        ball_events = sorted(
            ((s, raw) for s, raw in pending if s is not None),
            key=lambda item: item[0],
        )
        other_events = [raw for s, raw in pending if s is None]

        for seq, raw in ball_events:
            if seq <= conn.last_sent_seq:
                continue
            await self._safe_send(conn, raw)
            conn.last_sent_seq = seq

        for raw in other_events:
            await self._safe_send(conn, raw)

        conn.state = "live"
        await self._safe_send(
            conn,
            json.dumps({"type": "replay_complete", "lastSeq": conn.last_sent_seq}, separators=(",", ":")),
        )

    async def broadcast_raw(self, match_id: str, raw_json: str) -> None:
        room = list(self._rooms.get(match_id, ()))
        if not room:
            return

        # Extract seq only for ball events to maintain strict ordering & dedup
        seq: int | None = None
        if '"type":"ball"' in raw_json or '"type": "ball"' in raw_json:
            try:
                parsed = json.loads(raw_json)
                if parsed.get("type") == "ball" and isinstance(parsed.get("seq"), int):
                    seq = parsed["seq"]
            except json.JSONDecodeError:
                seq = None

        dead: list[ClientConnection] = []
        send_tasks = []

        for conn in room:
            if conn.state == "replaying":
                conn.live_buffer.append((seq, raw_json))
                continue
            if seq is not None and seq <= conn.last_sent_seq:
                continue
            if seq is not None:
                conn.last_sent_seq = seq
            send_tasks.append(self._send_or_mark_dead(conn, raw_json, dead))

        if send_tasks:
            await asyncio.gather(*send_tasks, return_exceptions=True)

        for conn in dead:
            self.unregister(conn)

    async def _send_or_mark_dead(
        self,
        conn: ClientConnection,
        raw_json: str,
        dead: list[ClientConnection],
    ) -> None:
        ok = await self._safe_send(conn, raw_json)
        if not ok:
            dead.append(conn)

    async def _safe_send(self, conn: ClientConnection, raw_json: str) -> bool:
        try:
            async with conn.send_lock:
                await asyncio.wait_for(conn.websocket.send_text(raw_json), timeout=2.0)
            return True
        except Exception:
            return False


ws_hub = WebSocketHub()
