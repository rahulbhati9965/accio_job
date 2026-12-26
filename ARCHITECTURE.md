# Krikbuzz Live — System Architecture

## 1. High-Level Topology

```mermaid
flowchart TB
    subgraph Clients["Clients"]
        PWA["React 19 + Vite + Tailwind PWA\n(Offline Scorecard, Web Push, Voice Ask)"]
        LOAD["50+ Concurrent WS Clients\n& Evaluation Contract Tests"]
    end

    subgraph Compute["Stateless API + WebSocket Fleet (G1)"]
        API1["FastAPI Instance #1 (:8000)\nREST + /ws + Leader Simulator"]
        API2["FastAPI Instance #2 (:8001)\nREST + /ws (Redis Subscriber)"]
    end

    subgraph Data["Persistent State & Messaging"]
        PG[("PostgreSQL 16 (:5433)\nusers, matches, balls, predictions,\nchat_messages, innings_summaries,\npush_subscriptions")]
        REDIS[("Redis 7 (:6379)\nPub/Sub: krikbuzz:match:*\nRate Limit Sorted Sets\nSimulator Leader Lock")]
    end

    subgraph AI["Non-Blocking AI Layer"]
        LLM["LLM Adapter (gemini-3.5-flash-lite\n/ Groq / OpenRouter / Fallback)"]
        VERIFY["Numeric Grounding Verifier\n& Out-of-Scope Refusal Gate"]
    end

    PWA <-->|"REST + /ws"| API1
    PWA <-->|"REST + /ws"| API2
    LOAD <-->|"/ws?matchId=demo&since=N"| API1
    LOAD <-->|"/ws?matchId=demo&since=N"| API2

    API1 <-->|"SQLAlchemy asyncpg"| PG
    API2 <-->|"SQLAlchemy asyncpg"| PG
    API1 <-->|"Pub/Sub + Locks"| REDIS
    API2 <-->|"Pub/Sub + Locks"| REDIS

    API1 -.->|"Bounded Async Queue"| LLM
    LLM --> VERIFY
    VERIFY -.->|"Persist & Publish commentary"| PG
    VERIFY -.->|"Publish commentary"| REDIS
```

---

## 2. Repository Layout

```text
.
├── docker-compose.yml              # PostgreSQL 16 (:5433) + Redis 7 (:6379)
├── .env.example                    # Safe env template (no secrets)
├── README.md                       # Quick start, contract, verified metrics
├── ARCHITECTURE.md                 # This document
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                 # FastAPI lifespan, CORS, /ws endpoint
│   │   ├── config.py               # Pydantic BaseSettings
│   │   ├── db/
│   │   │   ├── session.py          # AsyncEngine + async_sessionmaker
│   │   │   ├── models.py           # SQLAlchemy 2.0 schema & constraints
│   │   │   └── seed.py             # Idempotent 'demo' match & admin seed
│   │   ├── core/
│   │   │   ├── security.py         # bcrypt hashing, HS256 JWT, RBAC guards
│   │   │   └── cricket.py          # Pure scorecard math, scoring, grounding utils
│   │   ├── ws/
│   │   │   ├── hub.py              # Buffer-and-merge replay & pre-serialized fan-out
│   │   │   └── pubsub.py           # Redis Pub/Sub bridge + in-memory fallback
│   │   ├── services/
│   │   │   ├── matches.py          # Atomic record_ball(), replay, cycle looping
│   │   │   ├── simulator.py        # Leader-elected demo loop (<= 3 s interval)
│   │   │   ├── predictions.py      # Over lock enforcement, 10/3/0 scoring, leaderboard
│   │   │   ├── chat.py             # Redis sliding-window RL + 2-layer moderation
│   │   │   ├── ai_provider.py      # Keep-alive httpx Gemini/Groq/OpenRouter adapter
│   │   │   ├── ai_features.py      # Commentary queue, Ask Q&A, G2 innings summary
│   │   │   └── push.py             # VAPID Web Push wicket alerts
│   │   └── api/
│   │       ├── schemas.py          # Pydantic request validators
│   │       └── routes.py           # Required REST contract
│   └── tests/
│       ├── test_cricket.py         # Unit tests (6/6)
│       ├── test_contract.py        # End-to-end API/WS contract tests (6/6)
│       └── load_ws.py              # 50-client <1s SLA + reconnect replay benchmark
└── frontend/
    ├── vite.config.ts              # Vite proxy + vite-plugin-pwa (injectManifest)
    └── src/
        ├── sw.ts                   # Workbox precache + Web Push handler
        ├── App.tsx                 # Live WS client, offline fallback, responsive shell
        ├── lib/                    # API client, offlineStore, push subscription helper
        └── components/             # ScoreHeader, CommentaryFeed, Predict, Chat, Ask, Admin, Auth
```

---

## 3. Gap-Free Reconnect Replay Protocol (M3 + G1)

A naive reconnect (`SELECT ... WHERE seq > since`, then subscribe to live room) drops any ball committed **between** the DB read and subscription. Krikbuzz Live eliminates that race using a **buffer-and-merge** protocol:

```mermaid
sequenceDiagram
    participant C as Reconnecting Client (lastSeq=40)
    participant WS as FastAPI WS Hub
    participant DB as PostgreSQL
    participant R as Redis Pub/Sub

    C->>WS: Connect /ws?matchId=demo&since=40
    Note over WS: 1. Register socket in state="replaying"<br/>with per-connection live_buffer=[]
    par Catch-up Query
        WS->>DB: SELECT * FROM balls WHERE match_id='demo' AND seq > 40 ORDER BY seq ASC
        DB-->>WS: Balls 41, 42
    and Concurrent Live Delivery
        R-->>WS: Live ball seq=43 arrives
        Note over WS: Appended to live_buffer (held)
    end
    WS-->>C: Send seq=41, seq=42 (last_sent_seq=42)
    Note over WS: 2. Drain live_buffer strictly where seq > last_sent_seq<br/>(deduplicates any overlap)
    WS-->>C: Send seq=43 (last_sent_seq=43)
    WS-->>C: Send { "type": "replay_complete", "lastSeq": 43 }
    Note over WS: 3. Switch state="live"
    R-->>WS: Live ball seq=44 arrives
    WS-->>C: Send seq=44 immediately
```

### Monotonic `seq` Across Infinite Demo Loops
- When the `demo` match finishes Innings 2, `matches.cycle` increments (`1 → 2 → 3`), `current_innings` resets to `1`, and `target` clears — **while `matches.last_seq` never resets**.
- Replay queries filter by `(match_id, seq > since)` globally; scorecard computation filters by `(match_id, cycle, innings)`.

### Broadcast Performance Practices
- **Pre-serialized JSON once per event per instance** before writing to room sockets.
- **Row lock (`SELECT ... FOR UPDATE`)** on `matches` inside `record_ball()` serializes concurrent writers so `seq` has zero gaps or races.
- **Per-connection send timeout (`2.0s`)** evicts stalled clients so one slow mobile link cannot delay the other 49 fans.
- **Redis leader lock (`krikbuzz:lock:simulator`)** ensures only one instance drives the `demo` loop when running 2+ instances behind a load balancer.

---

## 4. Database Schema & Key Constraints

| Table | Key Columns | Constraints / Indexes |
|---|---|---|
| `users` | `id`, `email`, `password_hash`, `name`, `role` | `UNIQUE(email)`, `CHECK(role IN ('fan','admin'))` |
| `matches` | `id`, `title`, `team_a`, `team_b`, `overs_per_innings`, `status`, `cycle`, `current_innings`, `last_seq`, `target`, `simulator_paused` | `PK(id)` |
| `balls` | `id`, `match_id`, `seq`, `cycle`, `innings`, `over`, `legal_ball_in_over`, `ball_label`, `is_legal`, `batter`, `non_striker`, `bowler`, `runs_batter`, `extras_runs`, `extra_type`, `total_runs`, `is_wicket`, `wicket_type`, `dismissed_batter`, `commentary` | `UNIQUE(match_id, seq)`, `INDEX(match_id, cycle, innings, over)` |
| `predictions` | `id`, `match_id`, `cycle`, `user_id`, `innings`, `over`, `bucket`, `actual_runs`, `actual_bucket`, `points_awarded`, `scored_at` | `UNIQUE(match_id, cycle, user_id, innings, over)`, `CHECK(bucket IN ('0-5','6-10','11+'))` |
| `chat_messages` | `id`, `match_id`, `user_id`, `user_name`, `text`, `created_at` | `INDEX(match_id, created_at)` |
| `innings_summaries` | `id`, `match_id`, `cycle`, `innings`, `summary_text`, `highlights`, `stats_snapshot` | `UNIQUE(match_id, cycle, innings)` |
| `push_subscriptions` | `id`, `match_id`, `user_id`, `endpoint`, `p256dh`, `auth` | `UNIQUE(endpoint)` |

---

## 5. AI Pipeline & Anti-Hallucination Guardrails (M5, M6, G2)

1. **Non-Blocking Ball Commentary (M6a):**
   - `record_ball()` commits to PostgreSQL and immediately publishes `type: "ball"` to Redis/WS.
   - Commentary runs in a bounded background task (`asyncio.Semaphore(2)`, `4.0s` timeout) using **only** single-ball facts JSON.
   - Output passes `verify_numeric_grounding()`; on failure/timeout, deterministic broadcast phrasing is persisted and emitted as `type: "commentary"` referencing `{ seq }`.
2. **Grounded "Ask the Match" (M6b):**
   - Pure Python (`build_match_facts_snapshot()`) computes the canonical `MATCH_FACTS` JSON straight from PostgreSQL.
   - Pre-LLM scope regex refuses out-of-scope questions (ball speed, DRS, weather, historical world cups, debut matches, trivia, future predictions) immediately.
   - LLM (`gemini-3.5-flash-lite`, `temperature: 0`, HTTP keep-alive pool, `3.0s`/`3.2s` bounded timeout) returns strict JSON `{ answer, refused, citations }`.
   - Post-generation **numeric whitelist verifier** extracts every number from `answer` and checks it against all numeric values present in `MATCH_FACTS`; ungrounded answers are replaced with a safe deterministic reply or refusal.
3. **Two-Layer Chat Moderation (M5):**
   - Redis sliding-window rate limit runs first (**5 messages / 10 seconds** per `(user_id, match_id)` → `HTTP 429`).
   - Layer 1: normalized regex/leetspeak/spam filter (instant, zero cost → `HTTP 422`).
   - Layer 2: Gemini safety classifier (`1.5s` timeout) catches subtle harassment/hostility → `HTTP 422` (never persisted or broadcast).
4. **Innings Summary (G2):**
   - Triggered once per `(match_id, cycle, innings)` on innings completion; produces a summary + 3 highlights checked against the innings facts snapshot.

### Security Notes
- Passwords hashed with `bcrypt` (cost 10); stateless `HS256` JWT Bearer tokens.
- Signup ignores client-supplied roles and always writes `role = 'fan'`.
- Gemini API key is passed via `x-goog-api-key` HTTP header (never query string) and error logs redact URLs and secrets.

---

## 6. Scaling Analysis: What Breaks First at 100,000 Concurrent Fans?

1. **Single-node WebSocket memory, OS file descriptors & broadcast CPU:** ~100k concurrent sockets saturate one Python event loop, GC, and NIC egress. *Mitigation:* horizontal fleet of stateless WS gateways (or Go/uWebSockets edge tier) behind an L4/L7 load balancer with tuned `ulimit` and pre-serialized fan-out.
2. **Reconnect thundering herd on PostgreSQL:** A carrier blip causing 20k–30k simultaneous `?since=<seq>` reconnects will hammer Postgres. *Mitigation:* serve recent replays (last ~500 balls) from a Redis Stream or in-memory ring buffer, use jittered client backoff, and serve cached scorecard snapshots for very stale clients.
3. **DB write/read contention during over-end scoring & leaderboard:** Updating 50k predictions inside the hot ball transaction locks rows. *Mitigation:* move prediction scoring to a batched async worker queue and maintain the live leaderboard in a Redis Sorted Set (`ZINCRBY`) rather than `GROUP BY`.
4. **Fan-scaled AI/moderation endpoints:** Commentary runs **once per ball** (constant cost), whereas `/ask` and chat moderation scale with fan count. *Mitigation:* cache `/ask` answers per `(matchId, seq, normalizedQuestion)`, enforce strict rate limits, and keep Layer 1 heuristic filtering in front of the LLM.
5. **Single Redis Pub/Sub shard bandwidth:** One Redis instance broadcasting to dozens of WS pods becomes a fan-out bottleneck. *Mitigation:* Redis Cluster / sharded pub-sub, NATS JetStream, or tree-structured edge fan-out.

---

## 7. Key Engineering Trade-offs

| Decision | Chosen Approach | Trade-off / Alternative Considered |
|---|---|---|
| **WebSocket protocol** | Native FastAPI WebSockets (`/ws`) | Socket.IO adds rooms/reconnect helpers, but breaks standard WS contract tests expecting raw JSON over `/ws?matchId=...&since=...`. |
| **Looping demo match `seq`** | Keep `last_seq` strictly monotonic; increment `cycle` | Resetting `seq = 1` per match would be simpler visually, but silently breaks reconnecting clients holding `since=240`. |
| **Split hosting (Vercel + Render)** | React PWA on Vercel; FastAPI + Postgres + Redis on Render | Vercel Serverless cannot hold persistent `/ws` connections or run the 2.5 s background simulator loop; Render handles long-running stateful processes while Vercel serves the PWA over global HTTPS CDN. |
| **AI moderation latency vs. recall** | Layer 1 instant regex + Layer 2 LLM (`1.5 s` timeout) | Pure regex misses subtle harassment; pure LLM adds latency and cost. Layering blocks obvious abuse in `<1 ms` and still catches subtle toxicity while staying inside the 10 s rate-limit window. |
| **Deterministic AI fallback** | Pure-Python `MATCH_FACTS` + numeric whitelist + templates | Slightly less conversational when an LLM times out or hits a 503 spike, but guarantees zero hallucinated stats and 100% uptime. |
| **Scoreboard computation** | Recompute from cycle balls (`<= ~300` rows for T5/T20) | Avoids drift between cached counters and ball rows (single source of truth). At higher scale, incremental snapshots + Redis caches replace full scans. |
