# Krikbuzz Live

A mobile-first, real-time cricket match centre built with **Python (FastAPI)**, **PostgreSQL**, **Redis Pub/Sub**, native **WebSockets**, and a **React + Vite + Tailwind PWA**.

## Live Deployment

- **Web App (Vercel):** https://krikbuzz-live-mu-azure.vercel.app
- **API & WebSocket (Render):** https://krikbuzz-live-api-1ula.onrender.com (Health: `/api/health`, Swagger: `/docs`)

## Test Logins

- **Admin account (seeded automatically):** `admin@krikbuzz.live` / `Admin@12345` *(or the `ADMIN_PASSWORD` configured in your environment)*
- **Fan account:** Sign up directly in the UI (**Sign in → Create a fan account**) or via `POST /api/auth/signup` — the server always assigns `role: "fan"`.

## Feature Status

| Area | Requirement | Status | Verification |
|---|---|---|---|
| **M1** | Auth & roles (`fan`, `admin` server-enforced) | Complete | `test_auth_roles_and_admin_guard` passed |
| **M2** | Sequenced live feed + exact scorecard | Complete | 6/6 `test_cricket.py` unit tests passed |
| **M3** | WS fan-out `< 1 s` + ordered reconnect replay | Complete | 50/50 clients, `max = 78.0 ms`, replay `[564, 565, 566]` |
| **M4** | Predictions, over locking, 10/3/0 scoring, leaderboard | Complete | `test_predictions_locking_scoring_and_no_duplicates` passed |
| **M5** | Fan chat, 5/10 s rate limit (`429`), AI moderation (`422`) | Complete | Layer 1 + live Gemini Layer 2 harassment block (`422`) verified |
| **M6** | Non-blocking AI commentary & grounded "Ask the match" | Complete | Live `gemini-3.5-flash-lite`, `usedFallback: false`, out-of-scope refusals verified |
| **M7** | Mobile-first UI, loading/empty/error states, a11y basics | Complete | Deployed on Vercel, responsive layout, `aria-live` & ARIA roles |
| **G1** | Scale WS hub across 2 instances with Redis Pub/Sub | Complete | Live `:8000 → Redis → :8001` verified (`65.8 ms`) |
| **G2** | AI innings summary with 3 highlights | Complete | Persisted automatically in `innings_summaries` per innings |
| **Bonus 1** | Web Push notifications for wickets | Complete | VAPID enabled live on Render (`enabled: true`) + SW handler |
| **Bonus 2** | PWA offline scorecard | Complete | Workbox `sw.js` + `localStorage` snapshot + offline banner |
| **Bonus 3** | Voice "Ask the match" | Complete | Web Speech API (`en-IN`) mic input inside Ask AI panel |

## Key Features

- **M1 Auth & Roles:** Signup/login with `bcrypt` hashing and `HS256` JWT Bearer tokens. Server enforces `fan` role on signup; `POST /api/matches/:id/simulate` is strictly admin-only (`401` unauthenticated, `403` fan).
- **M2 Live Feed & Scorecard:** Atomic, row-locked delivery recording (`seq` strictly monotonic across looping demo cycles). Accurate cricket math for legal deliveries, extras (wides, no-balls, byes, leg-byes), overs, run rate, bowler-credited wickets (excluding run-outs), and target/RRR.
- **M3 Realtime & Gap-Free Replay:** Native WebSocket hub at `/ws?matchId=<id>&since=<seq>` using a **buffer-and-merge** protocol so reconnecting clients receive every missed ball in ascending order before live events — zero gaps, zero duplicates.
- **M4 Predictions & Leaderboard:** Predict next over's runs bucket (`0-5`, `6-10`, `11+`). Locked the instant the over starts, one prediction per fan per over (DB `UNIQUE` constraint), transactional scoring (`10` exact, `3` adjacent, `0` opposite), live leaderboard updates via WS.
- **M5 Moderated Fan Chat:** Realtime match chat with a Redis sliding-window rate limit (**5 messages / 10 seconds** → HTTP `429`) and two-layer moderation (fast normalized abuse/spam filter + LLM classifier → HTTP `422`).
- **M6 Grounded AI:**
  - **Ball commentary:** Non-blocking async queue (never delays `type: "ball"`), generated strictly from single-ball facts with numeric verification and deterministic fallback.
  - **"Ask the match":** Builds a canonical `MATCH_FACTS` snapshot from PostgreSQL, refuses out-of-scope questions (ball speed, DRS, weather, historical trivia, future predictions), runs at `temperature: 0`, and verifies every number against stored data before responding.
- **G1 Multi-Instance Scaling:** Redis Pub/Sub bridge fans out events across 2+ FastAPI instances with a Redis leader lock so exactly one simulator drives `demo`.
- **G2 Innings Summary:** Grounded 3-highlight summary emitted once per completed innings.
- **Bonus (+30):**
  - **PWA Offline Scorecard:** Workbox service worker + cached last-synced scorecard banner and auto-replay on reconnect.
  - **Web Push Wicket Alerts:** VAPID-backed push notifications on every wicket.
  - **Voice "Ask the match":** Web Speech API mic input inside the Ask AI panel.

---

## Documentation

- Architecture diagrams, replay race-condition protocol, DB schema, AI guardrails, and 100k-fan scaling analysis: [ARCHITECTURE.md](./ARCHITECTURE.md)

## Verified Contract & Benchmark Results

- **Unit tests (`backend/tests/test_cricket.py`):** 6/6 passed (extras, legal balls, run-out wicket attribution, prediction buckets/scoring, over lock, numeric grounding verifier).
- **Contract tests (`backend/tests/test_contract.py`):** 6/6 passed with live **Gemini `gemini-3.5-flash-lite`** enabled (health, auth/RBAC, sequenced replay, predictions lock/score/no-dup, chat `422`/`429`, Ask grounding/refusal). Total suite: **12/12 passed in 12.85 s**.
- **50-client WS Load & Replay (`backend/tests/load_ws.py`):**
  - Connected & synced: `50/50` clients
  - Delivery latency: `p50 = 72.5 ms`, `p95 = 77.3 ms`, **`max = 78.0 ms`** (well under the 1000 ms SLA)
  - Reconnect replay: exact missed balls `[564, 565, 566]` delivered in order.
- **G1 Cross-instance Redis Pub/Sub (`:8000` → Redis → `:8001`):**
  - Verified live: ball `seq=387` delivered from `api-1` to a WS client connected to `api-2` in **`65.8 ms`**.
- **Live Gemini AI verification (`gemini-3.5-flash-lite`):**
  - Grounded `/ask` returned `usedFallback: false`, `grounded: true`.
  - Out-of-scope `/ask` traps (ball speed, debut match) returned `refused: true`.
  - Layer 2 subtle harassment chat blocked with `HTTP 422` (`category: "harassment"`).
  - Non-blocking commentary delivered live after `type: "ball"`.

---

## Quick Start

### 1. Start PostgreSQL & Redis
```powershell
docker compose up -d
```

### 2. Configure Environment
Copy `.env.example` to `.env` (already generated for local dev; add `GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY` if you want live LLM phrasing — deterministic grounded fallbacks work out of the box when unset).

### 3. Run FastAPI Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
- API & docs: `http://localhost:8000/docs`
- Health: `http://localhost:8000/api/health`
- Seeded admin login: `admin@krikbuzz.live` / `Admin@12345`

### 4. Run Second Backend Instance (G1 Redis Pub/Sub Demo)
In a separate terminal:
```powershell
cd backend
$env:PORT=8001; $env:INSTANCE_ID="api-2"; $env:SIMULATOR_ENABLED="false"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8001
```
Both instances share PostgreSQL and Redis Pub/Sub (`krikbuzz:match:demo`), so a client connected to `:8001` receives every ball simulated on `:8000`.

### 5. Run Mobile-First React PWA
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

### 6. Run Tests & Load Benchmark
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_cricket.py -v
.\.venv\Scripts\python.exe -m pytest tests/test_contract.py -v
.\.venv\Scripts\python.exe tests/load_ws.py
```

---

## Required API & WebSocket Contract

| Endpoint | Auth | Notes |
|---|---|---|
| `GET /api/health` | Public | `{ "status": "ok" }` |
| `POST /api/auth/signup` | Public | `{ email, password, name }` → `{ token, user }` (forces `role: "fan"`) |
| `POST /api/auth/login` | Public | `{ email, password }` → `{ token, user }` |
| `GET /api/matches` | Public | Includes always-live `demo` match |
| `GET /api/matches/:id/balls?since=<seq>` | Public | `{ "balls": [...] }` strictly `seq > since` |
| `WS /ws?matchId=<id>&since=<seq>` | Public | Replays missed balls in order, then live events (`type: "ball"`, increasing `seq`) |
| `POST /api/matches/:id/predictions` | Bearer | `{ innings, over, bucket }` (`0-5`, `6-10`, `11+`), 1-indexed `over` |
| `GET /api/matches/:id/leaderboard` | Public (opt Bearer) | Live rankings + user history when authenticated |
| `POST /api/matches/:id/chat` | Bearer | `{ text }`, 5 msg/10s (`429`), AI moderation (`422`) |
| `POST /api/matches/:id/ask` | Bearer | `{ question }` → `{ answer, refused, grounded, citations }` |
| `POST /api/matches/:id/simulate` | Admin | Trigger/inject ball, pause, resume, reset cycle (`401`/`403` otherwise) |

---

## AI Usage Log

- **Development assistance:** Used Google Antigravity (AI coding assistant) for architecture planning, FastAPI/SQLAlchemy/React scaffolding, test generation, deployment config (`Dockerfile`, `render.yaml`, `vercel.json`), and documentation.
- **Runtime AI model:** Google Gemini (`gemini-3.5-flash-lite`) via header-authenticated REST (`x-goog-api-key`) with HTTP keep-alive pooling for (1) non-blocking 1-line ball commentary, (2) grounded "Ask the match" Q&A, (3) Layer 2 subtle chat moderation, and (4) G2 3-highlight innings summaries.
- **Issues caught & fixed during testing:**
  - Switched from `gemini-2.5-flash` (404 for new keys) to `gemini-3.5-flash-lite` and moved the API key from URL query string to the `x-goog-api-key` header so keys never appear in logs.
  - Added `timeout=1.5s` on LLM chat moderation and `asyncio.wait_for` (`3.2s`) on `/ask` so sequential rate-limit tests stay cleanly within the 10 s window.
  - Expanded out-of-scope refusal regexes (`debut`, `previous match`, `captain`) so fallback mode refuses non-match stats cleanly.
  - Added `postgres://` / `postgresql://` → `postgresql+asyncpg://` auto-normalization for Render managed Postgres.
- **Human actions & verification:** Configured GitHub repo, Render blueprint, Gemini API key, and Vercel deployment; rotated secrets as needed; verified live API/UI.

## Walkthrough Notes

1. **How does a reconnecting fan get missed balls?**
   - Client tracks `lastSeq` and reconnects to `/ws?matchId=demo&since=<lastSeq>` with jittered exponential backoff.
   - Server registers the socket in `replaying` state with a per-connection `live_buffer` **before** querying PostgreSQL (`seq > since ORDER BY seq ASC`).
   - Missed balls are sent first, then `live_buffer` is drained strictly for `seq > last_sent_seq`, followed by `replay_complete` and transition to `live`. Demo looping increments `cycle` without resetting `seq`.
2. **How do you stop the AI from inventing stats?**
   - Pure code computes `MATCH_FACTS` straight from PostgreSQL. Out-of-scope questions are refused before calling the LLM. LLM runs at `temperature: 0` with strict JSON output. A server-side numeric grounding verifier checks every emitted number against the facts whitelist and falls back to a safe deterministic answer/refusal if any number is ungrounded.
3. **What breaks first at 100,000 fans?**
   - Single-node WS memory/FD limits & broadcast CPU → horizontal fleet of stateless WS gateways + pre-serialized fan-out.
   - Reconnect thundering herd on Postgres → Redis Stream / in-memory ring buffer for recent replay + jittered backoff.
   - DB contention during over-end scoring & leaderboards → async batched scoring queue + Redis Sorted Set leaderboard.
   - Fan-scaled AI traffic (`/ask` & chat moderation) → cache `/ask` per `(matchId, seq, question)`, keep heuristic pre-filter in front of LLM.
   - Single Redis Pub/Sub shard bandwidth → Redis Cluster / NATS JetStream / edge fan-out tier.
