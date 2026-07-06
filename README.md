# ⚽ FanCompass — GenAI Stadium Assistant for FIFA World Cup 2026

FanCompass is a smart, multilingual stadium assistant that enhances the tournament
experience for **fans** (and by extension helps organizers and venue staff) during the
FIFA World Cup 2026. Fans ask questions in their own language — *"¿Dónde está el baño
más cercano?"*, *"Which gate is fastest?"*, *"I use a wheelchair, where can I get help?"*
— and get practical, context-aware answers grounded in live venue data.

---

## Chosen vertical

**Fan Experience: multilingual navigation, accessibility, and crowd-aware real-time
assistance inside the stadium.**

The solution covers several of the challenge's focus areas at once:

| Focus area | How FanCompass addresses it |
|---|---|
| Navigation | Zone-to-zone walking routes with step-by-step directions and walk times |
| Crowd management | Live (simulated) per-gate congestion with queue estimates and a "fastest gate" recommendation |
| Accessibility | Step-free gate preference, wheelchair-accessible facility filtering, accessibility services desk lookup |
| Multilingual assistance | Claude answers in the fan's own language; the offline engine understands common Spanish/French phrasings |
| Transportation | Live status of rail/metro/bus/parking options per stadium |
| Real-time decision support | The gate recommendation logic weighs wait time **and** accessibility; the live panel refreshes every 30 s |

## Architecture & approach

```
Browser (accessible vanilla JS/HTML/CSS)
   │  JSON over HTTP (no key ever reaches the client)
   ▼
FastAPI  ──  input validation · rate limiting · security headers
   │
   ├── StadiumAssistant (GenAI orchestrator)
   │      ├── Claude (claude-opus-4-8) with TOOL USE ── manual agentic loop
   │      │      tools: list_stadiums · get_gate_status · find_facilities
   │      │             get_route · get_transport_status · get_matches
   │      └── FallbackAssistant (rule-based) ── used when no API key / API failure
   │
   └── StadiumService (deterministic domain logic)
          └── stadiums.json  (3 venues: NY/NJ, Azteca, BC Place + match schedule)
```

**How the GenAI part works.** The backend runs a manual tool-use loop against the
Anthropic Messages API: Claude receives the fan's question plus the stadium context,
decides which operational tools to call (e.g. `get_gate_status` for "which gate is
fastest?"), receives the JSON results, and composes a grounded answer **in the user's
language**. The system prompt enforces safety rules (no medical advice, emergencies →
alert stewards), accessibility-first behavior, and "never invent stadium data".
Prompt caching is enabled on the system prompt to cut cost/latency.

**Logical decision making.** The domain layer makes real decisions, not just lookups:

- *Gate recommendation*: shortest estimated wait, with **step-free gates winning ties**
  so the default suggestion is always accessible.
- *Routing*: BFS over the stadium's zone-adjacency graph → shortest concourse path with
  an estimated walk time.
- *Nearest-facility widening*: if a facility type doesn't exist in the fan's zone, the
  fallback engine widens the search and routes them to the nearest alternative.

**Graceful degradation.** If `ANTHROPIC_API_KEY` is not set — or any API call fails —
requests are answered by a deterministic rule-based engine over the *same* data and
logic. The product never hard-fails in front of a fan, and the whole project can be
run, demoed and tested **without any API key**. The UI labels such answers
"offline mode".

**Simulated real-time feeds.** Gate congestion and transport status are generated from
a stable hash of `(entity id, 10-minute time bucket)`: values change over time like a
real feed, but are fully deterministic for a fixed clock — which makes them unit-testable.
In production these would be replaced by turnstile telemetry and transit APIs behind the
same `StadiumService` interface.

## Running it

```bash
python -m venv .venv
# Windows:
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python run.py
# macOS/Linux:
# .venv/bin/pip install -r requirements.txt && .venv/bin/python run.py
```

Open **http://127.0.0.1:8000**. That's it — it runs in offline mode out of the box.

To enable the full GenAI experience, set your key first (see `.env.example`):

```bash
# Windows (PowerShell):  $env:ANTHROPIC_API_KEY = "sk-ant-..."
# macOS/Linux:           export ANTHROPIC_API_KEY="sk-ant-..."
```

### Deployment (optional)

This is a Python FastAPI **server**, so it needs a host that runs Python processes —
**Netlify/GitHub Pages will not work** (they only serve static sites and JS functions).

- **Render** (free tier, recommended): the repo includes a [`render.yaml`](render.yaml)
  blueprint — create a new "Blueprint" service pointing at this repo and it deploys
  automatically. Add `ANTHROPIC_API_KEY` as a dashboard environment variable to enable
  full GenAI mode (it works in offline mode without it).
- **Railway / Heroku-style hosts**: the included [`Procfile`](Procfile) works as-is.
- The app automatically binds to `0.0.0.0:$PORT` when the platform injects `PORT`.

### Tests

```bash
.venv\Scripts\python -m pytest -q     # 54 tests, all offline, ~2 s
```

Coverage: domain logic (deterministic congestion, routing BFS, filters, error paths),
the tool dispatch layer, the fallback engine's intent detection (incl. Spanish/French
keywords), the assistant's tool-use loop (Anthropic API mocked), and the HTTP API
(validation, 404/400 mapping, rate limiting, security headers).

## API overview

| Endpoint | Purpose |
|---|---|
| `POST /api/chat` | Ask the assistant (message + optional history + stadium id) |
| `GET /api/health` | Liveness + whether GenAI mode is active |
| `GET /api/stadiums` | List venues |
| `GET /api/stadiums/{id}/gates` | Live gate congestion + recommendation |
| `GET /api/stadiums/{id}/facilities` | Facility search (type / zone / accessible-only filters) |
| `GET /api/stadiums/{id}/transport` | Transit & parking status |
| `GET /api/stadiums/{id}/matches` | Match schedule |

Interactive docs at `/docs` (OpenAPI).

## Security

- **No secrets in the repo** — the API key is read from the environment only and never
  reaches the browser; all model calls happen server-side.
- **Strict input validation** — Pydantic bounds on message length (2000 chars), history
  size (20 turns), role whitelist (`user`/`assistant` only — the client cannot inject
  `system` turns), and a strict stadium-id pattern.
- **Rate limiting** — per-IP sliding window (20 req/min) on the chat endpoint.
- **Security headers** — CSP (`default-src 'self'`), `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.
- **XSS-safe rendering** — the frontend inserts all dynamic content via `textContent`,
  never `innerHTML`.
- **Grounded answers** — the model can only report data returned by the tools; tool
  errors are returned as structured JSON so failures degrade into clarifying questions,
  not hallucinations.

## Accessibility

- Semantic landmarks (`header`/`main`/`aside`/`footer`), labelled regions, a skip link.
- Chat log is `role="log"` + `aria-live="polite"` so screen readers announce replies.
- All controls keyboard-operable with a visible 3px focus outline; high-contrast palette.
- `prefers-reduced-motion` respected; animations disabled for users who opt out.
- Product-level accessibility: step-free gate recommendations, wheelchair-accessible
  facility filtering, and an accessibility-first system prompt.

## Efficiency

- Prompt caching on the static system prompt + tool definitions.
- Bounded conversation history (last 10 turns) keeps token usage flat.
- The fallback path costs zero tokens; live-panel data comes from cheap local endpoints,
  not the model.
- Single small JSON dataset loaded once at startup; no database needed for the demo.

## Assumptions

1. Stadium layouts are simplified to four concourse zones (north/east/south/west) in a
   ring; real deployments would use finer-grained indoor maps behind the same interface.
2. Gate congestion and transport status are **simulated** deterministic feeds standing
   in for turnstile/transit telemetry; stadium and match data are illustrative, not
   official FIFA data.
3. One server process (in-memory rate limiter); horizontal scaling would swap in Redis.
4. The rule-based fallback answers in English (with Spanish/French keyword
   understanding); full multilingual replies are provided by the Claude path.
5. Anthropic Claude (`claude-opus-4-8`) is the GenAI provider; the model id is
   configurable via `FANCOMPASS_MODEL`.

## Project structure

```
app/
  main.py               FastAPI app: routes, validation, rate limit, headers
  config.py             environment-driven settings
  data/stadiums.json    venue dataset (gates, facilities, transport, matches)
  services/stadium_service.py   deterministic domain logic + simulated feeds
  ai/assistant.py       Claude tool-use loop with graceful degradation
  ai/tools.py           tool schemas + dispatch to the domain service
  ai/fallback.py        rule-based offline engine (same data, zero tokens)
static/                 accessible vanilla JS/HTML/CSS frontend
tests/                  54 offline tests (pytest)
run.py                  dev entry point
```
