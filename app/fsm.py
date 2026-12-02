"""SYSOP-96 session state machine.

States (see .kiro/steering/bbs-protocol.md): DIALUP, LOGIN, MAIN_MENU, BOARDS,
SYSOP_CHAT, CODE_DOOR, LEADERBOARD. Sub-views live in session ctx.
The server owns all text and layout; the browser is a dumb terminal.
"""
from __future__ import annotations

import re
import uuid

from . import challenges, db, llm, nodes, sandbox, screens, termfmt

STATES = ("DIALUP", "LOGIN", "MAIN_MENU", "BOARDS", "SYSOP_CHAT", "CODE_DOOR",
          "LEADERBOARD")
HOTKEYS = ("B", "S", "D", "L", "M", "Q")
HANDLE_RE = re.compile(r"^[A-Za-z0-9_-]{2,12}$")
MAX_LINE = 200
MAX_BODY_LINES = 20
MAX_BODY_CHARS = 1500
MAX_CODE_LINES = 60
MAX_CODE_CHARS = sandbox.MAX_CODE_CHARS
MAX_SYSOP_LINES = 12
QUIZ_XP = 5

MENU_TARGET = {"B": ("BOARDS", {"view": "boards"}),
               "S": ("SYSOP_CHAT", {"quiz": None}),
               "D": ("CODE_DOOR", {"view": "menu"}),
               "L": ("LEADERBOARD", {})}


# ------------------------------------------------------------------ output
def _fit(lines: list[str]) -> list[str]:
    """Last line of defence for the 80-column rule."""
    out: list[str] = []
    for ln in lines:
        out.extend(termfmt.hard_split(ln.rstrip(), termfmt.WIDTH))
    return out


def _is_free(s: dict) -> bool:
    """Free-text modes: bare letters are text, commands need a slash."""
    st, view = s["state"], s["ctx"].get("view")
    return (st == "SYSOP_CHAT"
            or (st == "BOARDS" and view in ("post_subject", "post_body"))
            or (st == "CODE_DOOR" and view == "play"))


def _mode(s: dict) -> tuple[str, str, list[str]]:
    """(prompt, input kind, hotkeys) for the current state."""
    st, view = s["state"], s["ctx"].get("view")
    if st == "DIALUP":
        return "ENTER> ", "dial", []
    if st == "LOGIN":
        return "HANDLE> ", "line", []
    if st == "MAIN_MENU":
        return "CMD> ", "key", list(HOTKEYS)
    if st == "LEADERBOARD":
        return "CMD> ", "key", list(HOTKEYS)
    if st == "BOARDS":
        if view == "thread":
            return "CMD> ", "key", ["B", "M", "Q"]
        if view == "post_subject":
            return "SUBJECT> ", "line", []
        if view == "post_body":
            return f"{len(s['ctx'].get('buf', [])) + 1:02d}> ", "line", []
        return "CMD> ", "line", []
    if st == "SYSOP_CHAT":
        return "YOU> ", "line", []
    if view == "play":
        return f"{len(s['ctx'].get('buf', [])) + 1:02d}> ", "line", []
    return "DOOR> ", "line", []


def _body(conn, s: dict) -> list[str]:
    """Full screen for the current state/view."""
    st, ctx, handle = s["state"], s["ctx"], s["handle"]
    if st == "DIALUP":
        return screens.dialup()
    if st == "LOGIN":
        return screens.login()
    if st == "MAIN_MENU":
        u = db.user_stats(conn, handle)
        rows, extra = nodes.active_nodes(conn, handle)
        return screens.main_menu(handle, u["xp"], u["posts"], rows, extra)
    if st == "LEADERBOARD":
        return screens.leaderboard(db.leaderboard(conn), handle,
                                   db.rank_of(conn, handle))
    if st == "SYSOP_CHAT":
        return screens.sysop_intro(handle)
    if st == "CODE_DOOR":
        if ctx.get("view") == "play":
            return screens.door_play(challenges.get(ctx["cid"]))
        solved = db.solved_ids(conn, handle)
        return screens.door_menu([(c, c.id in solved) for c in challenges.CHALLENGES])
    view = ctx.get("view", "boards")
    if view == "boards":
        return screens.boards_list(db.list_boards(conn))
    if view == "threads":
        board = db.get_board(conn, ctx["board"])
        rows = db.list_threads(conn, ctx["board"])
        ctx["tids"] = [r["id"] for r in rows]
        return screens.threads_list(board, rows)
    if view == "thread":
        th = db.get_thread(conn, ctx["tid"])
        board = db.get_board(conn, th["board_id"])
        return screens.thread_view(board["name"], th, db.thread_posts(conn, th["id"]))
    if view == "post_subject":
        return screens.post_subject()
    return screens.post_body()


def out(conn, s: dict, pre: list[str] | None = None, redraw: bool = True,
        sound: str | None = None, slow: int = 0) -> dict:
    """Build a Reply. redraw=False appends `pre` to the scrollback only."""
    lines = list(pre or [])
    if redraw:
        lines += _body(conn, s)
    prompt, kind, keys = _mode(s)
    return {
        "state": s["state"], "screen": "\n".join(_fit(lines)), "prompt": prompt,
        "input": kind, "clear": redraw, "sound": sound, "slow": slow, "keys": keys,
        "handle": s["handle"],
    }


def _err(conn, s: dict, hint: str) -> dict:
    return out(conn, s, screens.syntax_error(hint), redraw=False, sound="error")


def _goto(s: dict, state: str, ctx: dict | None = None) -> None:
    s["state"], s["ctx"] = state, dict(ctx or {})


# ---------------------------------------------------------------- sessions
def new_session(conn) -> tuple[dict, dict]:
    s = {"sid": uuid.uuid4().hex, "state": "DIALUP", "handle": None, "ctx": {}}
    db.save_session(conn, s)
    conn.commit()
    return s, out(conn, s)


def resume(conn, sid: str) -> tuple[dict, dict] | None:
    s = db.load_session(conn, sid)
    if s is None or s["state"] not in STATES:
        return None
    if s["state"] not in ("DIALUP", "LOGIN") and not s["handle"]:
        return None
    return s, out(conn, s)


def step(conn, s: dict, text: str) -> dict:
    """Apply one line of input and return the Reply. Persists the session."""
    line = termfmt.ascii_only(str(text)).split("\n")[0][:MAX_LINE]
    reply = _dispatch(conn, s, line)
    if s["handle"]:
        db.touch_user(conn, s["handle"])
    db.save_session(conn, s)
    conn.commit()
    return reply


# ---------------------------------------------------------------- dispatch
def _hangup(conn, s: dict) -> dict:
    if s["handle"]:
        db.mark_offline(conn, s["handle"])
    s["handle"] = None
    _goto(s, "DIALUP")
    return out(conn, s, screens.no_carrier(), sound="error")


def _dispatch(conn, s: dict, line: str) -> dict:
    st, cmd = s["state"], line.strip().upper()
    if st == "DIALUP":
        return _dial(conn, s, cmd)
    if st == "LOGIN":
        return _login(conn, s, line.strip(), cmd)
    free = _is_free(s)
    if cmd == "/Q" or (cmd == "Q" and not free):
        return _hangup(conn, s)
    if cmd == "/M" or (cmd == "M" and not free):
        _goto(s, "MAIN_MENU")
        return out(conn, s)
    handler = {"MAIN_MENU": _main_menu, "LEADERBOARD": _leaderboard,
               "BOARDS": _boards, "SYSOP_CHAT": _sysop,
               "CODE_DOOR": _door}[st]
    return handler(conn, s, line, cmd)


def _dial(conn, s: dict, cmd: str) -> dict:
    if cmd not in ("", "DIAL"):
        return _err(conn, s, "Press ENTER to dial in.")
    _goto(s, "LOGIN")
    pre = list(screens.CONNECT_LINES) + [""]
    return out(conn, s, pre, sound="handshake", slow=len(screens.CONNECT_LINES))


def _login(conn, s: dict, raw: str, cmd: str) -> dict:
    if cmd == "/Q":
        return _hangup(conn, s)
    if not raw:
        handle = db.next_guest_handle(conn)
    elif HANDLE_RE.match(raw) and raw.upper() not in db.RESERVED_HANDLES:
        handle = raw.upper()
    else:
        return _err(conn, s, "Handles are 2 to 12 characters of A-Z 0-9 _ - "
                    "and cannot be a reserved name. Type /Q to hang up.")
    db.get_or_create_user(conn, handle)
    s["handle"] = handle
    _goto(s, "MAIN_MENU")
    return out(conn, s, sound="ding")


def _main_menu(conn, s: dict, line: str, cmd: str) -> dict:
    if cmd in MENU_TARGET:
        state, ctx = MENU_TARGET[cmd]
        _goto(s, state, ctx)
        return out(conn, s)
    return _err(conn, s, "Press B, S, D, L, M or Q.")


def _leaderboard(conn, s: dict, line: str, cmd: str) -> dict:
    if cmd in MENU_TARGET:
        state, ctx = MENU_TARGET[cmd]
        _goto(s, state, ctx)
        return out(conn, s)
    return _err(conn, s, "Press B, S, D or L, M for the menu, Q to quit.")


# ------------------------------------------------------------------ boards
def _boards(conn, s: dict, line: str, cmd: str) -> dict:
    ctx = s["ctx"]
    view = ctx.get("view", "boards")
    if view == "boards":
        if cmd.isdigit() and db.get_board(conn, int(cmd)):
            ctx.update(view="threads", board=int(cmd))
            return out(conn, s)
        return _err(conn, s, "Enter a board number, M for the menu or Q to quit.")
    if view == "threads":
        if cmd == "B":
            ctx.update(view="boards")
            return out(conn, s)
        if cmd == "P":
            ctx.update(view="post_subject")
            return out(conn, s)
        tids = ctx.get("tids", [])
        if cmd.isdigit() and 1 <= int(cmd) <= len(tids):
            ctx.update(view="thread", tid=tids[int(cmd) - 1])
            return out(conn, s)
        return _err(conn, s, "Enter a thread number, P to post, B for boards.")
    if view == "thread":
        if cmd == "B":
            ctx.update(view="threads")
            return out(conn, s)
        return _err(conn, s, "Press B for threads, M for the menu, Q to quit.")
    if cmd == "/C":
        ctx.update(view="threads", buf=[])
        return out(conn, s, ["Draft discarded."])
    if view == "post_subject":
        subject = line.strip()
        if not 2 <= len(subject) <= 50:
            return _err(conn, s, "Subject must be 2 to 50 characters. /C cancels.")
        ctx.update(view="post_body", subject=subject, buf=[])
        return out(conn, s)
    return _post_body_line(conn, s, line)


def _post_body_line(conn, s: dict, line: str) -> dict:
    ctx = s["ctx"]
    buf: list[str] = ctx.setdefault("buf", [])
    if line.strip() != ".":
        if len(buf) >= MAX_BODY_LINES:
            return _err(conn, s, "Body is full (20 lines). End with a dot (.)")
        if sum(len(b) for b in buf) + len(line) > MAX_BODY_CHARS:
            return _err(conn, s, "Body is over 1500 characters. End with a dot (.)")
        buf.append(line)
        return out(conn, s, [], redraw=False)
    body = "\n".join(buf).strip()
    if not body:
        return _err(conn, s, "Empty post. Type some text, or /C to cancel.")
    handle = s["handle"]
    tid = db.add_thread(conn, ctx["board"], ctx["subject"], handle, body)
    ans = llm.ask(ctx["subject"] + ". " + body, quiz=False, client=handle)
    reply = termfmt.strip_markdown(ans.text).strip()[: llm.MAX_ANSWER_CHARS]
    db.add_post(conn, tid, "AI_SYSOP", reply, is_ai=True)
    ctx.clear()
    ctx.update(view="thread", tid=tid)
    return out(conn, s, ["POST SAVED. AI_SYSOP replied."], sound="ding")


# ------------------------------------------------------------------- sysop
def _sysop(conn, s: dict, line: str, cmd: str) -> dict:
    ctx, handle = s["ctx"], s["handle"]
    text = line.strip()
    if not text:
        return _err(conn, s, "Type a question, /M for the menu or /Q to quit.")
    quiz = ctx.get("quiz")
    if cmd == "/C":
        ctx["quiz"] = None
        return out(conn, s, ["SYSOP> Quiz skipped. Ask away."], redraw=False)
    if quiz and quiz.get("keys") and not text.endswith("?"):
        ctx["quiz"] = None
        if llm.grade(quiz["keys"], text):
            db.add_xp(conn, handle, QUIZ_XP)
            msg = f"Correct, {handle}. +{QUIZ_XP} XP. Ask me something else."
        else:
            msg = "Not quite. RTFM and ask me again, or try the next quiz."
        return out(conn, s, termfmt.prefixed("SYSOP> ", msg), redraw=False,
                   sound="ding" if "Correct" in msg else "error")
    ans = llm.ask(text, quiz=True, client=handle)
    body = termfmt.prefixed("SYSOP> ", termfmt.strip_markdown(ans.text))
    lines = [""] + body[:MAX_SYSOP_LINES]
    if ans.quiz:
        lines += [""] + termfmt.prefixed("QUIZ> ", ans.quiz)
    ctx["quiz"] = {"keys": ans.keys} if ans.quiz else None
    return out(conn, s, lines + [""], redraw=False, sound="ding")


# -------------------------------------------------------------------- door
def _door(conn, s: dict, line: str, cmd: str) -> dict:
    ctx = s["ctx"]
    if ctx.get("view") != "play":
        if cmd.isdigit() and challenges.get(int(cmd)):
            ctx.update(view="play", cid=int(cmd), buf=[], hint=False)
            return out(conn, s)
        return _err(conn, s, "Enter a challenge number 1-5, M for menu, Q to quit.")
    ch = challenges.get(ctx["cid"])
    if cmd == "/C":
        _goto(s, "CODE_DOOR", {"view": "menu"})
        return out(conn, s, ["Challenge abandoned."])
    if cmd == "/H":
        ctx["hint"] = True
        return out(conn, s, termfmt.prefixed("HINT> ", ch.hint + " (XP halved)"),
                   redraw=False)
    buf: list[str] = ctx.setdefault("buf", [])
    if line.strip() != ".":
        if len(buf) >= MAX_CODE_LINES or sum(map(len, buf)) + len(line) > MAX_CODE_CHARS:
            return _err(conn, s, "Code buffer full. End with a dot (.) or /C.")
        buf.append(line.rstrip())
        return out(conn, s, [], redraw=False)
    if not any(b.strip() for b in buf):
        return _err(conn, s, "No code entered. Type your function first.")
    return _judge(conn, s, ch)


def _judge(conn, s: dict, ch) -> dict:
    ctx, handle = s["ctx"], s["handle"]
    res = sandbox.run_tests("\n".join(ctx["buf"]), ch.fn, list(ch.cases))
    if res.ok:
        xp = ch.xp // 2 if ctx.get("hint") else ch.xp
        granted = db.award_door_xp(conn, handle, ch.id, xp)
        pre = [f"{res.message} ({res.passed}/{res.total})",
               f"+{granted} XP" if granted else "Already solved earlier: 0 XP."]
        _goto(s, "CODE_DOOR", {"view": "menu"})
        return out(conn, s, pre, sound="ding")
    pre = termfmt.prefixed("DOOR> ", f"{res.message} ({res.passed}/{res.total} passed)")
    if res.failure:
        f = res.failure
        pre += termfmt.prefixed("  call: ", f"{ch.fn}({', '.join(map(repr, f['args']))})")
        pre += termfmt.prefixed("  want: ", repr(f["expected"]))
        pre += termfmt.prefixed("  got:  ", str(f["got"]))
    ctx["buf"] = []
    return out(conn, s, pre + ["Fix it and type the whole function again."],
               redraw=False, sound="error")
