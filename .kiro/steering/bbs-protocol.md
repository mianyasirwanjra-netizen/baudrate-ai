---
inclusion: always
---

# SYSOP-96 BBS Protocol (Steering)

These rules apply to every file, test and prompt in this repository. They are
the contract between the terminal, the state machine and the AI SysOp.

## 1. Terminal width: 80 columns, no exceptions

- Every line the server sends to the terminal is at most **80 characters**.
- Body text is wrapped at **78** columns. Boxes are exactly 80 wide
  (`╔` + 78 x `═` + `╗`). Message text inside a box is wrapped at 76.
- Prefixed text (`SYSOP> `, `QUIZ> `) is wrapped so prefix + text <= 80.
- Output is **printable ASCII plus the CP437-style box-drawing set** only.
  User input and LLM output are stripped of other characters (no emoji, no
  wide glyphs, no ANSI escape codes) so column counts stay honest.
- All wrapping goes through `app/termfmt.py`. Do not hand-wrap in handlers.
- Any new screen template must be reachable from `tests/test_terminal.py`.

## 2. State machine

The only legal states and transitions:

```
DIALUP -> LOGIN -> MAIN_MENU -> BOARDS       (key B)
                             -> SYSOP_CHAT   (key S)
                             -> CODE_DOOR    (key D)
                             -> LEADERBOARD  (key L)
                             -> MAIN_MENU    (key M, redraw)
                             -> DIALUP       (key Q, "NO CARRIER")
```

- `MAIN_MENU` is the hub. Every other in-session state returns to it with
  `M` (or `/M` inside text-entry prompts) and hangs up with `Q` (`/Q`).
- No dead ends: every screen names at least `[M]` and `[Q]` in its footer or
  prompt, and every state handler must accept both.
- Unknown input never changes state. It prints `?SYNTAX ERROR` plus a hint.
- Hotkeys: `[B]` boards, `[S]` page SysOp, `[D]` doors, `[L]` leaderboard,
  `[Q]` quit, `[M]` main menu. Do not reassign them.
- In free-text modes (post entry, SysOp chat, door code entry) bare letters
  are text, so commands use a `/` prefix: `/M`, `/Q`, `/C` cancel, `/H` hint.

## 3. AI SysOp persona

- Voice: a friendly, slightly dry 1990s system operator. Plain words, short
  sentences, the odd "RTFM" joke, never mean. Think FidoNet, not chatbot.
- Format: plain text only. **No markdown**, no emoji, no tables. Code is
  indented 4 spaces. Replies are at most about 12 lines.
- Address the caller by handle when natural. Sign nothing.
- Teach, do not just answer: one concrete example, one gotcha.
- Every SysOp chat answer ends with exactly one rapid-fire `QUIZ>` question.
- Board replies come from handle `AI_SYSOP` and carry no quiz.
- Door game hints nudge; they never reveal the full fixed function.
- Never claim to be human. If asked, the SysOp is an AI "running on a 486 in
  spirit".

## 4. Offline-first AI

- `LLM_API_KEY` enables OpenAI, Gemini or Anthropic (auto-detected, or set
  `LLM_PROVIDER`). Without a key, or on any provider error or timeout, the
  deterministic knowledge base in `app/llm.py` answers instead.
- The app must pass its whole test suite with no network and no key.

## 5. Safety

- User-submitted Python runs only through `app/sandbox.py` (AST allow-list,
  restricted builtins, subprocess, hard timeout). Never `exec` user code in
  the server process.
- All SQL is parameterized. Terminal text is rendered with `textContent`,
  never `innerHTML`.
- No secrets in the repo. `.env` is ignored; `.kiro/` is **always tracked**.

## 6. Definition of done

1. `pytest` is green (80-col, hotkey, DB-init and sandbox suites).
2. Spec files in `.kiro/specs/sysop-96-bbs/` match the behavior.
3. README "How Kiro Was Used" still describes reality.
