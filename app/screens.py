"""Screen templates. Pure functions that return lists of lines (<= 80 cols).

Every list goes through app/termfmt.py helpers; handlers never hand-wrap.
"""
from __future__ import annotations

import time

from . import termfmt as tf

BANNER = [
    r"  ____ __   __ ____   ___  ____       ___   __  ",
    r" / ___|\ \ / // ___| / _ \|  _ \     / _ \ / /_ ",
    r" \___ \ \ V / \___ \| | | | |_) |___| (_) | '_ \ ",
    r"  ___) | | |   ___) | |_| |  __/____|\__, | (_) |",
    r" |____/  |_|  |____/ \___/|_|          /_/ \___/ ",
]
PHONE = "555-0196"
CONNECT_LINES = [f"ATDT {PHONE}", "RINGING...", "CONNECT 9600/ARQ"]


def ago(ts: int) -> str:
    d = max(0, int(time.time()) - int(ts))
    if d < 3600:
        return f"{d // 60}m"
    if d < 86400:
        return f"{d // 3600}h"
    return f"{d // 86400}d"


def footer(free: bool = False, extra: str = "") -> list[str]:
    out = [""]
    if extra:
        out.append(extra)
    if free:
        out.append("[M] main menu  [Q] quit   (while typing use /M or /Q)")
    else:
        out.append("[M] main menu  [Q] quit")
    return out


def syntax_error(hint: str) -> list[str]:
    return ["?SYNTAX ERROR"] + tf.prefixed("HINT> ", hint)


def dialup() -> list[str]:
    rows = [tf.center(b, 76).rstrip() for b in BANNER]
    rows += [
        "",
        tf.center("S Y S O P - 9 6   B B S", 76),
        tf.center("An AI SysOp, a code dungeon and three message boards", 76),
        "",
        tf.center(f"Dial {PHONE}  -  9600 baud  -  8N1", 76),
    ]
    return tf.box(None, rows) + ["", "Press [ENTER] or click DIAL IN to connect."]


def login() -> list[str]:
    return [
        "",
        "Welcome, caller. Pick a handle: 2 to 12 characters, A-Z 0-9 _ -",
        "Press ENTER on an empty line for a GUEST handle.",
    ]


def main_menu(handle: str, xp: int, posts: int, node_rows: list[tuple],
              extra_nodes: int) -> list[str]:
    menu = tf.box("SYSOP-96 BBS  -  MAIN MENU", [
        f"Logged in as {handle}   XP: {xp}   Posts: {posts}",
        "",
        "[B] Message Boards     read and post, AI_SYSOP replies",
        "[S] Page the SysOp     ask a coding or study question",
        "[D] Doors              Syntax Dungeon, fix broken Python",
        "[L] Leaderboard        top callers by XP",
        "[M] Main menu          redraw this screen",
        "[Q] Quit               hang up (NO CARRIER)",
    ])
    table = tf.table(
        ["Node", "Handle", "Activity", "Idle"],
        [[str(n), h, a, i] for n, h, a, i in node_rows],
        [4, 12, 16, 5],
    )
    out = menu + ["", "Who is online:"] + table
    if extra_nodes:
        out.append(f"...and {extra_nodes} more callers")
    return out


def boards_list(rows) -> list[str]:
    table = tf.table(
        ["#", "Board", "Threads"],
        [[str(r["id"]), r["name"], str(r["n_threads"])] for r in rows],
        [2, 56, 7],
        right={0, 2},
    )
    return ["MESSAGE BOARDS", ""] + table + [""] + tf.wrap(
        "Enter a board number and press ENTER.") + footer()


def threads_list(board, rows) -> list[str]:
    table = tf.table(
        ["#", "Subject", "By", "Posts", "Age"],
        [[str(i), r["subject"], r["author"], str(r["n_posts"]), ago(r["created_at"])]
         for i, r in enumerate(rows, 1)],
        [2, 36, 12, 5, 4],
        right={0, 3},
    )
    return ([f"BOARD: {tf.trunc(board['name'], 70)}", ""] + table + [""]
            + footer(extra="Enter a thread number, [P] post, [B] boards."))


def thread_view(board_name: str, thread, posts) -> list[str]:
    out = tf.box(tf.trunc(thread["subject"], 74),
                 [f"Board: {board_name}   Started by {thread['author']}"])
    for p in posts:
        tag = " (AI)" if p["is_ai"] else ""
        out += ["", f"{p['author']}{tag}  {ago(p['created_at'])} ago"]
        out += ["  " + ln for ln in tf.wrap(p["body"], tf.TEXT_WIDTH - 2)]
    return out + footer(extra="[B] back to threads.")


def post_subject() -> list[str]:
    return ["NEW THREAD", "Subject (2 to 50 characters), or /C to cancel:"] + footer(
        free=True)


def post_body() -> list[str]:
    return (["Body: up to 20 lines. End with a line containing just a dot (.)",
             "or type /C to cancel."] + footer(free=True))


def sysop_intro(handle: str) -> list[str]:
    rows = ["Hello " + handle + ". SYSOP here, an AI running on a 486 in spirit.",
            "Ask about Python, algorithms or studying. One question per line.",
            "I end every answer with a QUIZ> line. Answer it for +5 XP.",
            "Use /C to skip a quiz."]
    return tf.box("PAGING THE SYSOP...", rows) + footer(free=True)


def door_menu(rows) -> list[str]:
    table = tf.table(
        ["#", "Challenge", "Type", "XP", "Done"],
        [[str(c.id), c.title, c.kind, str(c.xp), "yes" if done else "-"]
         for c, done in rows],
        [2, 22, 12, 3, 4],
        right={0, 3},
    )
    return (["DOOR: SYNTAX DUNGEON", "Fix the broken Python. Hidden tests decide.",
             ""] + table + [""] + footer(extra="Enter a challenge number."))


def door_play(ch) -> list[str]:
    out = tf.box(f"CHALLENGE {ch.id}: {ch.title}  [{ch.kind}]  {ch.xp} XP",
                 tf.wrap(ch.goal, 74))
    out += ["", "Broken code:"]
    for n, line in enumerate(ch.broken.split("\n"), 1):
        out += tf.hard_split(f"{n:2d}  {line}", tf.TEXT_WIDTH, "      ")
    out += ["", "Type your fixed function, one line at a time.",
            "End with a line containing just a dot (.)"]
    return out + footer(free=True, extra="/H hint (halves XP)  /C cancel")


def leaderboard(rows, me: str, mine: tuple[int, int] | None) -> list[str]:
    table = tf.table(
        ["Rank", "Handle", "XP", "Posts"],
        [[str(i), r["handle"], str(r["xp"]), str(r["posts"])]
         for i, r in enumerate(rows, 1)],
        [4, 14, 6, 5],
        right={0, 2, 3},
    )
    out = ["LEADERBOARD  -  TOP CALLERS", ""] + table
    if mine and mine[0] > len(rows):
        out += ["", f"You are {me}: rank {mine[0]} of {mine[1]}."]
    return out + footer(extra="[B] boards  [S] sysop  [D] doors  [L] redraw")


def no_carrier() -> list[str]:
    return ["", "NO CARRIER", ""]


def static_templates() -> dict[str, list[str]]:
    """Every fixed screen, for the 80-column tests."""
    return {
        "dialup": dialup(), "login": login(), "post_subject": post_subject(),
        "post_body": post_body(), "sysop_intro": sysop_intro("MAX_HANDLE12"),
        "no_carrier": no_carrier(), "connect": list(CONNECT_LINES),
        "syntax_error": syntax_error("x" * 300),
    }
