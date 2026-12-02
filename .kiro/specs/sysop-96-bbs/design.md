# SYSOP-96 Design

## Architecture

```
Browser (HTML5/CSS3/vanilla JS CRT terminal)
   |  POST /api/session            -> new session + DIALUP screen
   |  POST /api/input {sid,text}   -> Reply{state,screen,prompt,input,...}
   v
FastAPI (app/main.py)
   v
State machine  app/fsm.py  ----> app/screens.py + app/termfmt.py (80 cols)
   |        |        |
   |        |        +--> app/sandbox.py  (subprocess + AST allow-list)
   |        +-----------> app/llm.py      (OpenAI | Gemini | Anthropic | offline KB)
   +--------------------> app/db.py       (SQLite)
```

The server owns all logic and layout. The client is a dumb terminal that
types out text, forwards keys and plays optional modem audio. Payloads are a
few hundred bytes, which suits the "ultra-low-bandwidth" goal.

## State machine

```mermaid
stateDiagram-v2
    [*] --> DIALUP
    DIALUP --> LOGIN: ENTER / DIAL IN\n(ATDT, RINGING, CONNECT 9600/ARQ)
    LOGIN --> LOGIN: bad handle
    LOGIN --> MAIN_MENU: valid handle
    MAIN_MENU --> BOARDS: B
    MAIN_MENU --> SYSOP_CHAT: S
    MAIN_MENU --> CODE_DOOR: D
    MAIN_MENU --> LEADERBOARD: L
    MAIN_MENU --> MAIN_MENU: M
    BOARDS --> MAIN_MENU: M
    SYSOP_CHAT --> MAIN_MENU: M
    CODE_DOOR --> MAIN_MENU: M
    LEADERBOARD --> MAIN_MENU: M
    LEADERBOARD --> BOARDS: B
    LEADERBOARD --> SYSOP_CHAT: S
    LEADERBOARD --> CODE_DOOR: D
    BOARDS --> DIALUP: Q
    SYSOP_CHAT --> DIALUP: Q
    CODE_DOOR --> DIALUP: Q
    LEADERBOARD --> DIALUP: Q
    MAIN_MENU --> DIALUP: Q
```

### Sub-views (kept in `sessions.ctx`, not separate states)

| State | `ctx.view` values |
|-------|-------------------|
| BOARDS | `boards`, `threads`, `thread`, `post_subject`, `post_body` |
| SYSOP_CHAT | (single view; `ctx.quiz` holds the pending quiz) |
| CODE_DOOR | `menu`, `play` (`ctx.buf` holds typed code lines) |

## Reply contract

```json
{"state":"MAIN_MENU","screen":"...","prompt":"CMD> ","input":"key",
 "clear":true,"sound":null,"slow":0,"keys":["B","S","D","L","M","Q"],
 "handle":"GUEST_01"}
```

- `input`: `dial` (ENTER only), `key` (single keypress), `line` (text + ENTER).
- `slow`: number of leading lines the client prints with modem-like delays.
- `sound`: `handshake`, `ding`, `error` or null.

## SQLite schema

```sql
CREATE TABLE users (
  id INTEGER PRIMARY KEY,
  handle TEXT NOT NULL UNIQUE COLLATE NOCASE,
  created_at INTEGER NOT NULL,
  last_seen INTEGER NOT NULL DEFAULT 0,
  xp INTEGER NOT NULL DEFAULT 0,
  posts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE boards (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL
);
CREATE TABLE threads (
  id INTEGER PRIMARY KEY,
  board_id INTEGER NOT NULL REFERENCES boards(id),
  subject TEXT NOT NULL, author TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE posts (
  id INTEGER PRIMARY KEY,
  thread_id INTEGER NOT NULL REFERENCES threads(id),
  author TEXT NOT NULL, body TEXT NOT NULL,
  is_ai INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL
);
CREATE TABLE door_progress (
  user_id INTEGER NOT NULL REFERENCES users(id),
  challenge_id INTEGER NOT NULL, xp INTEGER NOT NULL, solved_at INTEGER NOT NULL,
  PRIMARY KEY (user_id, challenge_id)
);
CREATE TABLE sessions (
  sid TEXT PRIMARY KEY, state TEXT NOT NULL, handle TEXT,
  ctx TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
```

## Sandbox design

1. Parent: size limit, `ast.parse`, reject imports, dunder attributes,
   banned names (`exec`, `eval`, `open`, `getattr`, ...), strings containing
   `__`, and require a top-level `def <name>`.
2. Child: `python -I -c RUNNER` with JSON on stdin, restricted builtins,
   optional `resource` CPU/memory limits on POSIX, parent-enforced 3 s timeout.
3. Result is one JSON line: pass/fail, first failing case, or error text.

## AI design

`llm.ask(question, quiz, client)` -> `Answer(text, quiz, keys, source)`.
Provider call uses `httpx` with a 12 s timeout. Any exception falls through to
the offline knowledge base (keyword scoring over ~16 topics, each with an
answer, a quiz and answer keywords).

## Known limitations

- Handles are unauthenticated (like a 1990s guest account). Seeded handles are
  reserved.
- Sessions live in SQLite, so run one instance, or mount shared storage.
