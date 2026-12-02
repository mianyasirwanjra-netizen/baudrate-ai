"""Active node list: real recent callers plus simulated residents."""
from __future__ import annotations

import random
import time

from . import db

MAX_NODES = 8
SIM_HANDLES = ["ZEROCOOL", "NULLPTR", "DIALTONE", "BITRIPPER", "ACIDBURN",
               "PHREAKER", "MODEM_MIKE", "CRASHOVRD"]
ACTIVITY = {
    "BOARDS": "Reading Boards",
    "SYSOP_CHAT": "Paging SysOp",
    "CODE_DOOR": "Syntax Dungeon",
    "LEADERBOARD": "High Scores",
    "MAIN_MENU": "Main Menu",
    "LOGIN": "Logging In",
}
SIM_ACTIVITY = ["Reading Boards", "Syntax Dungeon", "Paging SysOp",
                "High Scores", "Main Menu", "Idle"]


def active_nodes(conn, me: str | None = None) -> tuple[list[tuple], int]:
    """Return ([(node, handle, activity, idle)], extra_real_callers)."""
    now = int(time.time())
    real = db.recent_users(conn)
    if me and all(r["handle"] != me for r in real):
        real = [{"handle": me, "last_seen": now}] + list(real)
    rows: list[tuple] = []
    for r in real[:MAX_NODES]:
        st = conn.execute(
            "SELECT state FROM sessions WHERE handle=? ORDER BY updated_at DESC LIMIT 1",
            (r["handle"],),
        ).fetchone()
        activity = ACTIVITY.get(st["state"], "Online") if st else "Online"
        idle = max(0, now - int(r["last_seen"]))
        rows.append((len(rows) + 1, r["handle"], activity, f"{idle // 60}:{idle % 60:02d}"))
    extra = max(0, len(real) - MAX_NODES)
    taken = {r[1].upper() for r in rows}
    rng = random.Random(now // 60)
    for h in SIM_HANDLES:
        if len(rows) >= MAX_NODES:
            break
        if h in taken:
            continue
        idle = rng.randint(0, 540)
        rows.append((len(rows) + 1, h, rng.choice(SIM_ACTIVITY),
                     f"{idle // 60}:{idle % 60:02d}"))
    return rows, extra
