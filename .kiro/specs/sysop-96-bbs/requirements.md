# SYSOP-96 Requirements (EARS)

Notation: **WHEN** (event), **WHILE** (state), **IF/THEN** (unwanted
behavior), **WHERE** (optional feature), otherwise ubiquitous.
"The system" is the FastAPI server plus the web terminal.

## R1 Terminal and protocol

- R1.1 The system shall limit every server-sent terminal line to 80 columns.
- R1.2 The system shall send only printable ASCII and box-drawing characters.
- R1.3 The system shall implement the states DIALUP, LOGIN, MAIN_MENU,
  BOARDS, SYSOP_CHAT, CODE_DOOR and LEADERBOARD and no others.
- R1.4 WHILE a session is in any state after LOGIN, WHEN the user enters `M`
  (or `/M` in a free-text prompt), the system shall return to MAIN_MENU.
- R1.5 WHILE a session is in any state after LOGIN, WHEN the user enters `Q`
  (or `/Q`), the system shall print NO CARRIER and return to DIALUP.
- R1.6 IF the input is not valid for the current state, THEN the system shall
  print `?SYNTAX ERROR` with a hint and keep the current state.
- R1.7 The system shall persist session state in SQLite so a browser reload
  with the same session id resumes at the same state.

## R2 Dial-up and login

- R2.1 WHEN the user presses ENTER or clicks DIAL IN in DIALUP, the system
  shall show `ATDT 555-0196`, `RINGING...`, `CONNECT 9600/ARQ` and enter LOGIN.
- R2.2 WHERE the user enabled sound, the terminal shall play a synthesized
  modem handshake (Web Audio API) during the connect sequence.
- R2.3 WHEN the user submits a handle of 2 to 12 characters from `A-Z 0-9 _ -`,
  the system shall create or reuse that user (case-insensitive, stored upper
  case) and show the welcome screen.
- R2.4 WHEN the handle is empty, the system shall assign `GUEST_nn`, the
  lowest unused number.
- R2.5 IF the handle is malformed or reserved, THEN the system shall reject it
  and prompt again.
- R2.6 The welcome screen shall list active nodes: simulated callers plus
  real users seen in the last 10 minutes.

## R3 Message boards

- R3.1 The system shall seed three boards: Python & AI, Data Structures &
  Algorithms, Exam & Study Help, each with realistic threads.
- R3.2 WHEN the user enters a board number, the system shall list its threads.
- R3.3 WHEN the user enters a thread number, the system shall show its posts.
- R3.4 WHEN the user enters `P` in a thread list, the system shall prompt for a
  subject (2 to 50 characters) and a body ended by a line containing `.`.
- R3.5 WHEN a post is saved, the system shall store a reply from `AI_SYSOP`
  and show the thread with that reply, wrapped to 80 columns.
- R3.6 IF `/C` is entered during post entry, THEN the system shall discard the
  draft and return to the thread list.
- R3.7 The system shall limit a post body to 20 lines and 1500 characters.

## R4 AI SysOp

- R4.1 WHERE `LLM_API_KEY` is set, the system shall request answers from the
  configured provider (OpenAI, Gemini or Anthropic).
- R4.2 IF no key is set, or the provider fails or times out, THEN the system
  shall answer from the built-in deterministic knowledge base.
- R4.3 WHEN a question is entered in SYSOP_CHAT, the system shall return a
  concise answer and exactly one quiz question.
- R4.4 WHEN the next line answers the quiz, the system shall grade it and
  award 5 XP for a correct answer, once per quiz, where a key is known.
- R4.5 The system shall limit LLM calls to 20 per handle per 5 minutes and
  use the offline knowledge base beyond that.

## R5 Syntax Dungeon door

- R5.1 The system shall provide five progressive broken-Python challenges:
  syntax error, logic error, off-by-one, empty-input edge case, infinite loop
  in binary search.
- R5.2 WHEN the user selects a challenge, the system shall show the broken
  code with line numbers and accept code lines until a line containing `.`.
- R5.3 WHEN code is submitted, the system shall validate it in the sandbox
  against hidden test cases.
- R5.4 The sandbox shall reject imports, dunder access, file/OS/eval access,
  and shall kill code that runs longer than 3 seconds.
- R5.5 WHEN all test cases pass for the first time, the system shall award the
  challenge XP (10, 20, 30, 50, 100) and update the leaderboard.
- R5.6 IF a hint was used, THEN the award shall be halved.
- R5.7 IF a challenge was already solved, THEN a later pass shall award 0 XP.
- R5.8 IF tests fail, THEN the system shall show the first failing case and
  let the user retry.

## R6 Leaderboard and node status

- R6.1 WHEN the user presses `L`, the system shall draw the top 10 handles by
  XP, then board posts, in an ASCII box-drawing table.
- R6.2 The leaderboard shall show the caller's own rank when outside the top 10.

## R7 Deployment and repo

- R7.1 The repo shall contain MIT `LICENSE`, `.gitignore` (keeping `.kiro/`
  tracked), `requirements.txt`, `Dockerfile`, `render.yaml` and `README.md`.
- R7.2 The server shall honor `PORT` and `SYSOP_DB` environment variables.
- R7.3 `GET /api/health` shall return HTTP 200 when the database is usable.

## R8 Web terminal

- R8.1 The page shall render phosphor green `#33ff33` text with amber
  `#ffb000` highlights and a CRT scanline overlay.
- R8.2 The terminal shall be fully keyboard-driven; single-key menus react
  without ENTER.
- R8.3 Sound shall be off by default and togglable.
- R8.4 The terminal shall insert server text with `textContent` only.
