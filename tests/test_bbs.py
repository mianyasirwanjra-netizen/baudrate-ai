"""SYSOP-96 test suite: 80 columns, state machine, DB, sandbox, door, API.

Runs with no network and no LLM key (steering section 4).
"""
from __future__ import annotations

import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import challenges, db, fsm, llm, sandbox, screens, termfmt  # noqa: E402

BOX_CHARS = set("╔╗╚╝═║╠╣┌┐└┘─│├┤┬┴┼")
ALLOWED = re.compile(r"^[\x20-\x7e]*$")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Fresh database per test, no key, no network."""
    monkeypatch.setenv("SYSOP_DB", str(tmp_path / "test.db"))
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    db.init_db()


class Caller:
    """Drives the state machine like the browser does."""

    def __init__(self):
        self.conn = db.connect()
        self.s, self.reply = fsm.new_session(self.conn)
        self.screens = [self.reply["screen"]]

    def send(self, text: str = "") -> dict:
        self.reply = fsm.step(self.conn, self.s, text)
        self.screens.append(self.reply["screen"])
        return self.reply

    @property
    def state(self) -> str:
        return self.s["state"]

    def login(self, handle: str = "tester") -> "Caller":
        self.send("")
        self.send(handle)
        assert self.state == "MAIN_MENU"
        return self

    def close(self):
        self.conn.close()


@pytest.fixture
def caller():
    c = Caller()
    yield c
    c.close()


def assert_80(text: str) -> None:
    for line in text.split("\n"):
        assert len(line) <= 80, f"{len(line)} cols: {line!r}"
        assert all(ch in BOX_CHARS or ALLOWED.match(ch) for ch in line), repr(line)


# ------------------------------------------------------------ 80 columns
def test_static_templates_fit_80_columns():
    for name, lines in screens.static_templates().items():
        for line in lines:
            assert len(line) <= 80, f"{name}: {line!r}"


def test_boxes_are_exactly_80_wide():
    for line in termfmt.box("TITLE", ["x" * 300, "short"]):
        assert len(line) == 80
    assert len(termfmt.box(None, ["a"])[0]) == 80


def test_wrap_and_prefixed_respect_limits():
    long = "word " * 80 + "x" * 200
    assert all(len(ln) <= 78 for ln in termfmt.wrap(long))
    assert all(len(ln) <= 80 for ln in termfmt.prefixed("SYSOP> ", long))
    assert all(len(ln) <= 80 for ln in termfmt.prefixed("QUIZ> ", long))
    assert all(len(ln) <= 80 for ln in termfmt.wrap("    " + "y" * 300))


def test_ascii_only_strips_emoji_and_ansi():
    dirty = "hi \x1b[31mred\x1b[0m \U0001F600 caf\u00e9\tend"
    clean = termfmt.ascii_only(dirty)
    assert "\x1b" not in clean and "\U0001F600" not in clean
    assert ALLOWED.match(clean)


def test_every_rendered_screen_in_a_full_walk_fits(caller):
    caller.login("walker")
    for key in ["B", "1", "1", "B", "P"]:
        caller.send(key)
    caller.send("/C")
    for line in ["M", "S", "Explain recursion with a long long answer please",
                 "/M", "D", "5", "/H", "/C", "M", "L", "M"]:
        caller.send(line)
    for text in caller.screens:
        assert_80(text)


# --------------------------------------------------------- state machine
def test_full_state_walk(caller):
    assert caller.state == "DIALUP"
    r = caller.send("")
    assert caller.state == "LOGIN" and r["sound"] == "handshake"
    assert "ATDT 555-0196" in r["screen"] and "CONNECT 9600/ARQ" in r["screen"]
    caller.send("tester")
    assert caller.state == "MAIN_MENU" and caller.s["handle"] == "TESTER"
    walk = [("B", "BOARDS"), ("M", "MAIN_MENU"), ("D", "CODE_DOOR"),
            ("M", "MAIN_MENU"), ("S", "SYSOP_CHAT"), ("/M", "MAIN_MENU"),
            ("L", "LEADERBOARD"), ("M", "MAIN_MENU"), ("Q", "DIALUP")]
    for key, expected in walk:
        caller.send(key)
        assert caller.state == expected, (key, caller.state)
    assert "NO CARRIER" in caller.reply["screen"]
    assert caller.s["handle"] is None


def test_states_are_the_legal_set():
    assert set(fsm.STATES) == {"DIALUP", "LOGIN", "MAIN_MENU", "BOARDS",
                               "SYSOP_CHAT", "CODE_DOOR", "LEADERBOARD"}


@pytest.mark.parametrize("key,state", [("B", "BOARDS"), ("S", "SYSOP_CHAT"),
                                       ("D", "CODE_DOOR"), ("L", "LEADERBOARD")])
def test_menu_hotkeys(caller, key, state):
    caller.login()
    caller.send(key)
    assert caller.state == state
    assert "[M]" in caller.reply["screen"] and "[Q]" in caller.reply["screen"]
    caller.send("/M")  # works in every state, including free-text ones
    assert caller.state == "MAIN_MENU"


@pytest.mark.parametrize("path", [
    ["B"], ["B", "1"], ["B", "1", "1"], ["B", "1", "P"], ["B", "1", "P", "A subject"],
    ["S"], ["D"], ["D", "1"], ["L"],
])
def test_no_dead_ends_m_and_q_work_everywhere(path):
    for exit_cmd, target in (("/M", "MAIN_MENU"), ("/Q", "DIALUP")):
        c = Caller().login(f"u{abs(hash(tuple(path) + (exit_cmd,))) % 10**6}")
        for step in path:
            c.send(step)
        c.send(exit_cmd)
        assert c.state == target, (path, exit_cmd, c.state)
        c.close()


def test_login_accepts_slash_q(caller):
    caller.send("")
    caller.send("/Q")
    assert caller.state == "DIALUP"


def test_unknown_input_never_changes_state(caller):
    caller.login()
    for junk in ["Z", "9", "hello", "!!", "BB"]:
        before = caller.state
        r = caller.send(junk)
        assert caller.state == before == "MAIN_MENU"
        assert "?SYNTAX ERROR" in r["screen"]
    caller.send("B")
    r = caller.send("999")
    assert caller.state == "BOARDS" and "?SYNTAX ERROR" in r["screen"]


def test_login_rules(caller):
    caller.send("")
    for bad in ["a", "x" * 13, "bad handle", "zerocool", "SYSOP", "ai_sysop", "n@me"]:
        r = caller.send(bad)
        assert caller.state == "LOGIN", bad
        assert "?SYNTAX ERROR" in r["screen"]
    caller.send("Good_Name-1")
    assert caller.s["handle"] == "GOOD_NAME-1"


def test_empty_handle_gets_lowest_free_guest():
    a = Caller(); a.send(""); a.send("")
    b = Caller(); b.send(""); b.send("")
    assert (a.s["handle"], b.s["handle"]) == ("GUEST_01", "GUEST_02")
    a.close(); b.close()


def test_session_resumes_from_db(caller):
    caller.login("resumer")
    caller.send("L")
    found = fsm.resume(caller.conn, caller.s["sid"])
    assert found and found[0]["state"] == "LEADERBOARD"
    assert found[0]["handle"] == "RESUMER"
    assert fsm.resume(caller.conn, "nope") is None


def test_main_menu_lists_nodes_and_rank_box(caller):
    caller.login()
    assert "Who is online" in caller.reply["screen"]
    caller.send("L")
    assert "LEADERBOARD" in caller.reply["screen"]
    assert "ZEROCOOL" in caller.reply["screen"]


# ---------------------------------------------------------------- boards
def test_post_flow_gets_ai_sysop_reply_without_quiz(caller):
    caller.login("poster")
    caller.send("B"); caller.send("1"); caller.send("P")
    caller.send("How do Python lists work?")
    for line in ["I want to understand list append.", "Any tips?"]:
        caller.send(line)
    r = caller.send(".")
    assert caller.state == "BOARDS" and caller.s["ctx"]["view"] == "thread"
    assert "AI_SYSOP" in r["screen"] and "QUIZ>" not in r["screen"]
    assert_80(r["screen"])
    posts = caller.conn.execute(
        "SELECT author,is_ai FROM posts ORDER BY id DESC LIMIT 2").fetchall()
    assert [(p["author"], p["is_ai"]) for p in posts] == [("AI_SYSOP", 1), ("POSTER", 0)]


def test_post_cancel_and_limits(caller):
    caller.login("limits")
    caller.send("B"); caller.send("1"); caller.send("P")
    assert "?SYNTAX ERROR" in caller.send("x")["screen"]        # subject too short
    caller.send("Valid subject")
    for i in range(fsm.MAX_BODY_LINES):
        caller.send(f"line {i}")
    assert "?SYNTAX ERROR" in caller.send("one too many")["screen"]
    caller.send("/C")
    assert caller.s["ctx"]["view"] == "threads"
    assert caller.conn.execute("SELECT COUNT(*) FROM threads").fetchone()[0] == 6


# ----------------------------------------------------------------- sysop
def test_sysop_answers_with_exactly_one_quiz(caller):
    caller.login()
    caller.send("S")
    r = caller.send("What is recursion?")
    assert r["screen"].count("QUIZ>") == 1 and "SYSOP>" in r["screen"]
    assert "**" not in r["screen"] and "```" not in r["screen"]
    assert_80(r["screen"])


def test_sysop_quiz_awards_xp_once(caller):
    caller.login("quizzer")
    caller.send("S")
    caller.send("What is recursion?")
    keys = caller.s["ctx"]["quiz"]["keys"]
    assert keys
    before = db.user_stats(caller.conn, "QUIZZER")["xp"]
    caller.send(keys[0])
    assert db.user_stats(caller.conn, "QUIZZER")["xp"] == before + fsm.QUIZ_XP
    caller.send(keys[0])  # no pending quiz now, so this is just a question
    assert db.user_stats(caller.conn, "QUIZZER")["xp"] == before + fsm.QUIZ_XP


def test_offline_llm_never_raises_and_rate_limit_falls_back(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "_call_provider",
                        lambda *a, **k: (_ for _ in ()).throw(TimeoutError()))
    ans = llm.ask("what is a stack?", client="t")
    assert ans.source == "offline-kb" and ans.text


def test_short_keywords_do_not_match_inside_words():
    # Regression for the len(k) >= 5 substring rule in offline_answer.
    ans = llm.offline_answer("hello there")
    assert "Welcome aboard" in ans.text


# ------------------------------------------------------------------- db
def test_db_init_is_idempotent_and_seeded(tmp_path):
    db.init_db(); db.init_db()
    with closing(db.connect()) as conn:
        count = lambda t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        assert count("boards") == 3 and count("threads") == 6
        assert count("users") == len(db.SEED_USERS)
        assert count("posts") == 12


def test_db_fresh_file_has_every_table(tmp_path):
    with closing(db.connect()) as conn:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "boards", "threads", "posts", "door_progress",
            "sessions"} <= names


def test_sql_is_parameterized_against_injection(caller):
    caller.login("x'); DROP TABLE users;--"[:12].replace("'", "").replace(";", ""))
    evil = "'; DROP TABLE users; --"
    caller.send("B"); caller.send("1"); caller.send("P")
    caller.send(evil + " subj")
    caller.send(evil); caller.send(".")
    with closing(db.connect()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 5


# --------------------------------------------------------------- sandbox
@pytest.mark.parametrize("ch", challenges.CHALLENGES, ids=lambda c: c.title)
def test_reference_solutions_pass_and_broken_code_fails(ch):
    good = sandbox.run_tests(ch.solution, ch.fn, list(ch.cases))
    assert good.ok and good.passed == good.total, good
    if ch.id != 5:  # the broken bsearch loops; covered by the timeout test
        bad = sandbox.run_tests(ch.broken, ch.fn, list(ch.cases))
        assert not bad.ok


@pytest.mark.parametrize("code", [
    "import os\ndef f(): return 1",
    "def f(): return open('x')",
    "def f(): return ().__class__",
    "def f(): return eval('1')",
    "def f(): return getattr(1, 'real')",
    "def f(): return '__import__'",
    "class A: pass\ndef f(): return 1",
])
def test_sandbox_rejects_forbidden_code(code):
    res = sandbox.run_tests(code, "f", [{"args": [], "expected": 1}])
    assert not res.ok and "FORBIDDEN" in res.message


def test_sandbox_syntax_and_missing_function():
    assert "SyntaxError" in sandbox.run_tests("def f(", "f", []).message
    assert "Define a top-level" in sandbox.run_tests("x = 1", "f", []).message
    assert "TOO LONG" in sandbox.run_tests("#" * 5000, "f", []).message


def test_sandbox_kills_infinite_loop():
    res = sandbox.run_tests("def f():\n    while True:\n        pass", "f",
                            [{"args": [], "expected": 1}])
    assert not res.ok and "TIMEOUT" in res.message


def test_sandbox_reports_first_failing_case():
    res = sandbox.run_tests("def f(a):\n    return a + 1", "f",
                            [{"args": [1], "expected": 2}, {"args": [5], "expected": 5}])
    assert not res.ok and res.passed == 1
    assert res.failure["expected"] == 5 and res.failure["got"] == "6"


# ------------------------------------------------------------------ door
def _solve(c: Caller, ch, hint: bool = False) -> dict:
    c.send("D"); c.send(str(ch.id))
    if hint:
        c.send("/H")
    for line in ch.solution.split("\n"):
        c.send(line)
    return c.send(".")


def test_door_awards_xp_once_and_updates_leaderboard(caller):
    caller.login("dungeon")
    ch = challenges.get(1)
    r = _solve(caller, ch)
    assert "ALL TESTS PASSED" in r["screen"] and f"+{ch.xp} XP" in r["screen"]
    assert db.user_stats(caller.conn, "DUNGEON")["xp"] == ch.xp
    r = _solve(caller, ch)
    assert "0 XP" in r["screen"]
    assert db.user_stats(caller.conn, "DUNGEON")["xp"] == ch.xp
    assert_80(r["screen"])


def test_door_hint_halves_award(caller):
    caller.login("hinter")
    ch = challenges.get(2)
    r = _solve(caller, ch, hint=True)
    assert f"+{ch.xp // 2} XP" in r["screen"]


def test_door_failure_shows_first_failing_case_and_allows_retry(caller):
    caller.login("retry")
    caller.send("D"); caller.send("2")
    for line in challenges.get(2).broken.split("\n"):
        caller.send(line)
    r = caller.send(".")
    assert caller.state == "CODE_DOOR" and caller.s["ctx"]["view"] == "play"
    assert "WRONG ANSWER" in r["screen"] and "want:" in r["screen"]
    assert_80(r["screen"])
    for line in challenges.get(2).solution.split("\n"):
        caller.send(line)
    assert "ALL TESTS PASSED" in caller.send(".")["screen"]


def test_door_hint_nudges_without_revealing_solution():
    for ch in challenges.CHALLENGES:
        assert ch.solution not in ch.hint


# ------------------------------------------------------------------- api
def test_api_round_trip_and_static_page(tmp_path):
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    import main

    with TestClient(main.app) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        page = client.get("/")
        assert page.status_code == 200 and "SYSOP-96" in page.text
        assert "innerHTML" not in page.text

        first = client.post("/api/session", json={}).json()
        sid = first["sid"]
        assert first["state"] == "DIALUP"
        r = client.post("/api/input", json={"sid": sid, "text": ""}).json()
        assert r["state"] == "LOGIN"
        r = client.post("/api/input", json={"sid": sid, "text": "apiuser"}).json()
        assert r["state"] == "MAIN_MENU" and r["input"] == "key"
        assert_80(r["screen"])
        again = client.post("/api/session", json={"sid": sid}).json()
        assert again["resumed"] and again["state"] == "MAIN_MENU"
        assert client.post("/api/input", json={"sid": "bogus", "text": ""}).status_code == 404
        cmd = client.post("/api/command", json={"sid": sid, "text": "L"}).json()
        assert cmd["state"] == "LEADERBOARD"
        fresh = client.post("/api/command", json={}).json()
        assert fresh["state"] == "DIALUP" and fresh["sid"] != sid
