"""SQLite storage: schema, seed data, sessions, users, XP."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import closing

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  handle TEXT NOT NULL UNIQUE COLLATE NOCASE,
  created_at INTEGER NOT NULL,
  last_seen INTEGER NOT NULL DEFAULT 0,
  xp INTEGER NOT NULL DEFAULT 0,
  posts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS boards (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  description TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS threads (
  id INTEGER PRIMARY KEY,
  board_id INTEGER NOT NULL REFERENCES boards(id),
  subject TEXT NOT NULL,
  author TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY,
  thread_id INTEGER NOT NULL REFERENCES threads(id),
  author TEXT NOT NULL,
  body TEXT NOT NULL,
  is_ai INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS door_progress (
  user_id INTEGER NOT NULL REFERENCES users(id),
  challenge_id INTEGER NOT NULL,
  xp INTEGER NOT NULL,
  solved_at INTEGER NOT NULL,
  PRIMARY KEY (user_id, challenge_id)
);
CREATE TABLE IF NOT EXISTS sessions (
  sid TEXT PRIMARY KEY,
  state TEXT NOT NULL,
  handle TEXT,
  ctx TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_threads_board ON threads(board_id);
CREATE INDEX IF NOT EXISTS idx_posts_thread ON posts(thread_id);
CREATE INDEX IF NOT EXISTS idx_users_seen ON users(last_seen);
"""

# Resident callers: seeded so the leaderboard and boards are alive on day one.
SEED_USERS = [
    ("ZEROCOOL", 120, 14),
    ("NULLPTR", 90, 9),
    ("DIALTONE", 60, 6),
    ("BITRIPPER", 30, 3),
    ("ACIDBURN", 10, 2),
]
RESERVED_HANDLES = {"SYSOP", "AI_SYSOP", "ADMIN", "ROOT", "SYSTEM"} | {
    u[0] for u in SEED_USERS
}

SEED_BOARDS = [
    (1, "Python & AI", "Python tricks, ML basics, prompt craft, tooling."),
    (2, "Data Structures & Algorithms", "Big-O, trees, graphs, interview prep."),
    (3, "Exam & Study Help", "Study plans, finals panic, memory tricks."),
]

HOUR = 3600
# (board, subject, author, age_hours, [(author, body, is_ai, age_hours)])
SEED_THREADS = [
    (1, "Why does my list change inside the function?", "NULLPTR", 50, [
        ("NULLPTR", "I pass a list to a function, append to it, and the caller's "
         "list changes too. Bug in Python?", 0, 50),
        ("AI_SYSOP", "Not a bug. Python passes references to objects. A list is "
         "mutable, so append() changes the one shared object. Copy it first "
         "with items = list(items) or items[:] if you need your own.", 1, 49),
    ]),
    (1, "Best way to call an LLM API from a script?", "ZEROCOOL", 30, [
        ("ZEROCOOL", "Using requests with a timeout. Anything smarter I should "
         "do for retries?", 0, 30),
        ("DIALTONE", "Add exponential backoff and cap the retries. And never "
         "hardcode the key, read it from an env var.", 0, 28),
    ]),
    (2, "Binary search keeps looping forever", "BITRIPPER", 40, [
        ("BITRIPPER", "My while lo < hi loop never ends on small lists. Help?", 0, 40),
        ("AI_SYSOP", "Check how you move the bounds. If you set lo = mid and mid "
         "can equal lo, nothing changes. Use lo = mid + 1 when the middle "
         "item is too small.", 1, 39),
    ]),
    (2, "Stack vs queue: when do I pick which?", "ACIDBURN", 20, [
        ("ACIDBURN", "Exam tomorrow. Quick rule of thumb for stack vs queue?", 0, 20),
        ("ZEROCOOL", "Stack = last in, first out (undo, recursion, parsing). "
         "Queue = first in, first out (BFS, print jobs).", 0, 19),
    ]),
    (3, "Finals in 3 days, how do I plan?", "DIALTONE", 12, [
        ("DIALTONE", "Four exams, 72 hours. Where do I even start?", 0, 12),
        ("AI_SYSOP", "Triage. List topics by weight and weakness. Work in 50 "
         "minute blocks with 10 minute breaks. Practice problems beat "
         "rereading notes. Sleep counts as studying.", 1, 11),
    ]),
    (3, "Spaced repetition: worth it?", "NULLPTR", 6, [
        ("NULLPTR", "Does flashcard spacing really beat cramming?", 0, 6),
        ("ZEROCOOL", "For facts and syntax, yes. Review at 1, 3, 7 and 14 days.", 0, 5),
    ]),
]


def db_path() -> str:
    default = "/tmp/sysop96.db" if os.getenv("VERCEL") else "sysop96.db"
    return os.environ.get("SYSOP_DB", default)


def connect() -> sqlite3.Connection:
    path = db_path()
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.DatabaseError:
        pass
    return conn


def init_db() -> None:
    """Create tables and seed data. Safe to call any number of times."""
    with closing(connect()) as conn:
        conn.executescript(SCHEMA)
        _seed(conn)
        conn.execute(
            "DELETE FROM sessions WHERE updated_at < ?", (int(time.time()) - 86400,)
        )
        conn.commit()


def _seed(conn: sqlite3.Connection) -> None:
    now = int(time.time())
    if conn.execute("SELECT COUNT(*) FROM boards").fetchone()[0] == 0:
        conn.executemany("INSERT INTO boards VALUES (?,?,?)", SEED_BOARDS)
        for board, subject, author, age, posts in SEED_THREADS:
            cur = conn.execute(
                "INSERT INTO threads (board_id, subject, author, created_at) "
                "VALUES (?,?,?,?)",
                (board, subject, author, now - age * HOUR),
            )
            for p_author, body, is_ai, p_age in posts:
                conn.execute(
                    "INSERT INTO posts (thread_id, author, body, is_ai, created_at) "
                    "VALUES (?,?,?,?,?)",
                    (cur.lastrowid, p_author, body, is_ai, now - p_age * HOUR),
                )
    for handle, xp, posts in SEED_USERS:
        conn.execute(
            "INSERT OR IGNORE INTO users (handle, created_at, last_seen, xp, posts) "
            "VALUES (?,?,0,?,?)",
            (handle, now - 90 * 86400, xp, posts),
        )


# ---------------------------------------------------------------- sessions
def save_session(conn: sqlite3.Connection, s: dict) -> None:
    now = int(time.time())
    conn.execute(
        "INSERT INTO sessions (sid, state, handle, ctx, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?) ON CONFLICT(sid) DO UPDATE SET state=excluded.state, "
        "handle=excluded.handle, ctx=excluded.ctx, updated_at=excluded.updated_at",
        (s["sid"], s["state"], s["handle"], json.dumps(s["ctx"]), now, now),
    )


def load_session(conn: sqlite3.Connection, sid: str) -> dict | None:
    row = conn.execute("SELECT * FROM sessions WHERE sid=?", (sid,)).fetchone()
    if row is None:
        return None
    return {
        "sid": row["sid"],
        "state": row["state"],
        "handle": row["handle"],
        "ctx": json.loads(row["ctx"]),
    }


# ------------------------------------------------------------------- users
def get_or_create_user(conn: sqlite3.Connection, handle: str) -> sqlite3.Row:
    now = int(time.time())
    conn.execute(
        "INSERT OR IGNORE INTO users (handle, created_at, last_seen) VALUES (?,?,?)",
        (handle, now, now),
    )
    conn.execute("UPDATE users SET last_seen=? WHERE handle=?", (now, handle))
    return conn.execute("SELECT * FROM users WHERE handle=?", (handle,)).fetchone()


def touch_user(conn: sqlite3.Connection, handle: str) -> None:
    conn.execute("UPDATE users SET last_seen=? WHERE handle=?", (int(time.time()), handle))


def mark_offline(conn: sqlite3.Connection, handle: str) -> None:
    conn.execute("UPDATE users SET last_seen=0 WHERE handle=?", (handle,))


def next_guest_handle(conn: sqlite3.Connection) -> str:
    taken = {
        r[0]
        for r in conn.execute("SELECT handle FROM users WHERE handle LIKE 'GUEST\\_%' ESCAPE '\\'")
    }
    n = 1
    while f"GUEST_{n:02d}" in taken:
        n += 1
    return f"GUEST_{n:02d}"


def recent_users(conn: sqlite3.Connection, within: int = 600) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT handle, last_seen FROM users WHERE last_seen >= ? "
        "ORDER BY last_seen DESC",
        (int(time.time()) - within,),
    ).fetchall()


def user_stats(conn: sqlite3.Connection, handle: str) -> sqlite3.Row:
    return conn.execute("SELECT * FROM users WHERE handle=?", (handle,)).fetchone()


# ------------------------------------------------------------------ boards
def list_boards(conn: sqlite3.Connection):
    return conn.execute(
        "SELECT b.id, b.name, b.description, "
        "(SELECT COUNT(*) FROM threads t WHERE t.board_id=b.id) AS n_threads "
        "FROM boards b ORDER BY b.id"
    ).fetchall()


def get_board(conn: sqlite3.Connection, board_id: int):
    return conn.execute("SELECT * FROM boards WHERE id=?", (board_id,)).fetchone()


def list_threads(conn: sqlite3.Connection, board_id: int, limit: int = 15):
    return conn.execute(
        "SELECT t.id, t.subject, t.author, t.created_at, "
        "(SELECT COUNT(*) FROM posts p WHERE p.thread_id=t.id) AS n_posts "
        "FROM threads t WHERE t.board_id=? "
        "ORDER BY COALESCE((SELECT MAX(created_at) FROM posts p WHERE p.thread_id=t.id), "
        "t.created_at) DESC LIMIT ?",
        (board_id, limit),
    ).fetchall()


def get_thread(conn: sqlite3.Connection, thread_id: int):
    return conn.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone()


def thread_posts(conn: sqlite3.Connection, thread_id: int, limit: int = 8):
    rows = conn.execute(
        "SELECT * FROM posts WHERE thread_id=? ORDER BY id DESC LIMIT ?",
        (thread_id, limit),
    ).fetchall()
    return list(reversed(rows))


def add_thread(conn, board_id: int, subject: str, author: str, body: str) -> int:
    now = int(time.time())
    cur = conn.execute(
        "INSERT INTO threads (board_id, subject, author, created_at) VALUES (?,?,?,?)",
        (board_id, subject, author, now),
    )
    tid = cur.lastrowid
    add_post(conn, tid, author, body, is_ai=False)
    return tid


def add_post(conn, thread_id: int, author: str, body: str, is_ai: bool) -> None:
    conn.execute(
        "INSERT INTO posts (thread_id, author, body, is_ai, created_at) VALUES (?,?,?,?,?)",
        (thread_id, author, body, 1 if is_ai else 0, int(time.time())),
    )
    if not is_ai:
        conn.execute("UPDATE users SET posts = posts + 1 WHERE handle=?", (author,))


# --------------------------------------------------------------- door / xp
def solved_ids(conn, handle: str) -> set[int]:
    rows = conn.execute(
        "SELECT d.challenge_id FROM door_progress d JOIN users u ON u.id=d.user_id "
        "WHERE u.handle=?",
        (handle,),
    ).fetchall()
    return {r[0] for r in rows}


def award_door_xp(conn, handle: str, challenge_id: int, xp: int) -> int:
    """Grant XP once per challenge. Returns XP granted (0 if already solved)."""
    user = conn.execute("SELECT id FROM users WHERE handle=?", (handle,)).fetchone()
    if user is None:
        return 0
    cur = conn.execute(
        "INSERT OR IGNORE INTO door_progress (user_id, challenge_id, xp, solved_at) "
        "VALUES (?,?,?,?)",
        (user["id"], challenge_id, xp, int(time.time())),
    )
    if cur.rowcount == 0:
        return 0
    conn.execute("UPDATE users SET xp = xp + ? WHERE id=?", (xp, user["id"]))
    return xp


def add_xp(conn, handle: str, xp: int) -> None:
    conn.execute("UPDATE users SET xp = xp + ? WHERE handle=?", (xp, handle))


# ------------------------------------------------------------- leaderboard
def leaderboard(conn, limit: int = 10):
    return conn.execute(
        "SELECT handle, xp, posts FROM users WHERE xp > 0 OR posts > 0 "
        "ORDER BY xp DESC, posts DESC, handle ASC LIMIT ?",
        (limit,),
    ).fetchall()


def rank_of(conn, handle: str) -> tuple[int, int] | None:
    me = conn.execute("SELECT xp, posts, handle FROM users WHERE handle=?", (handle,)).fetchone()
    if me is None:
        return None
    ahead = conn.execute(
        "SELECT COUNT(*) FROM users WHERE (xp > ?) OR (xp = ? AND posts > ?) "
        "OR (xp = ? AND posts = ? AND handle < ?)",
        (me["xp"], me["xp"], me["posts"], me["xp"], me["posts"], me["handle"]),
    ).fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM users WHERE xp > 0 OR posts > 0").fetchone()[0]
    return ahead + 1, total
