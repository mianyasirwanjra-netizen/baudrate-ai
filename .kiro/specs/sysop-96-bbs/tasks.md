# SYSOP-96 Implementation Plan

Each task references requirements in `requirements.md`.

- [x] 1. Kiro artifacts
  - [x] 1.1 Steering `bbs-protocol.md` (80 cols, persona, state machine)
  - [x] 1.2 Spec: requirements, design, tasks
  - [x] 1.3 Hook `validate-bbs-terminal.kiro.hook` (pytest on `.py` save)
- [x] 2. Foundation (R1, R7)
  - [x] 2.1 `app/termfmt.py`: wrap, box, table
  - [x] 2.2 `app/db.py`: schema, seed, sessions, XP
  - [x] 2.3 `app/screens.py`: static and rendered templates
- [x] 3. State machine `app/fsm.py` (R1, R2)
  - [x] 3.1 DIALUP, LOGIN, MAIN_MENU, global `M`/`Q`
  - [x] 3.2 BOARDS (R3)
  - [x] 3.3 SYSOP_CHAT (R4)
  - [x] 3.4 CODE_DOOR (R5)
  - [x] 3.5 LEADERBOARD (R6)
- [x] 4. AI: `app/llm.py` providers + offline KB + rate limit (R4)
- [x] 5. Sandbox: `app/sandbox.py` + `app/challenges.py` (R5)
- [x] 6. API: `app/main.py` (session, input, health) (R7)
- [x] 7. Web terminal: `static/` (R2.2, R8)
- [x] 8. Tests (hook targets)
  - [x] 8.1 80-column checks over every template and a full walk
  - [x] 8.2 Hotkey transitions, no dead ends
  - [x] 8.3 SQLite init clean and idempotent
  - [x] 8.4 Sandbox and door game
  - [x] 8.5 API round-trip
- [x] 9. Deployment: `Dockerfile`, `render.yaml`, `requirements.txt`
- [x] 10. Docs: `README.md`, `LICENSE`, `.gitignore`
- [ ] 11. Post-hackathon ideas
  - [ ] 11.1 Passworded accounts
  - [ ] 11.2 Multi-instance sessions (Postgres or Redis)
  - [ ] 11.3 More doors
