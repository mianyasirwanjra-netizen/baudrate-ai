"""Syntax Dungeon: five progressive broken-Python challenges."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Challenge:
    id: int
    title: str
    kind: str
    xp: int
    goal: str
    broken: str
    fn: str
    cases: tuple
    hint: str
    solution: str


def _c(args, expected):
    return {"args": args, "expected": expected}


CHALLENGES: tuple[Challenge, ...] = (
    Challenge(
        1, "The Missing Colon", "SYNTAX", 10,
        "add(a, b) must return the sum of a and b.",
        "def add(a, b)\n    return a + b",
        "add",
        (_c([2, 3], 5), _c([-1, 1], 0), _c([10, 32], 42)),
        "Python block headers (def, if, for) end with a certain punctuation mark.",
        "def add(a, b):\n    return a + b",
    ),
    Challenge(
        2, "Odd Behavior", "LOGIC", 20,
        "is_even(n) must return True for even numbers, False for odd ones.",
        "def is_even(n):\n    return n % 2 == 1",
        "is_even",
        (_c([4], True), _c([7], False), _c([0], True), _c([-2], True)),
        "What is n % 2 when n is even? Compare against that value.",
        "def is_even(n):\n    return n % 2 == 0",
    ),
    Challenge(
        3, "Off By One", "OFF-BY-ONE", 30,
        "sum_to(n) must return 1 + 2 + ... + n (and 0 when n is 0).",
        "def sum_to(n):\n    total = 0\n    for i in range(n):\n"
        "        total += i\n    return total",
        "sum_to",
        (_c([3], 6), _c([1], 1), _c([0], 0), _c([10], 55)),
        "range(n) stops before n. Where should the range start and stop?",
        "def sum_to(n):\n    total = 0\n    for i in range(1, n + 1):\n"
        "        total += i\n    return total",
    ),
    Challenge(
        4, "The Empty Room", "EDGE CASE", 50,
        "average(nums) returns the mean as a float, or 0.0 for an empty list.",
        "def average(nums):\n    return sum(nums) / len(nums)",
        "average",
        (_c([[2, 4, 6]], 4.0), _c([[]], 0.0), _c([[5]], 5.0), _c([[1, 2]], 1.5)),
        "Dividing by len([]) raises ZeroDivisionError. Guard the empty case first.",
        "def average(nums):\n    if not nums:\n        return 0.0\n"
        "    return sum(nums) / len(nums)",
    ),
    Challenge(
        5, "The Infinite Loop", "ALGORITHM", 100,
        "bsearch(items, target) returns the index of target in a sorted list,\n"
        "or -1. It hangs on most inputs. Fix it.",
        "def bsearch(items, target):\n    lo, hi = 0, len(items)\n"
        "    while lo < hi:\n        mid = (lo + hi) // 2\n"
        "        if items[mid] < target:\n            lo = mid\n"
        "        else:\n            hi = mid\n"
        "    if lo < len(items) and items[lo] == target:\n        return lo\n"
        "    return -1",
        "bsearch",
        (
            _c([[1, 3, 5, 7], 5], 2), _c([[1, 3, 5, 7], 7], 3),
            _c([[1, 3, 5, 7], 1], 0), _c([[1, 3, 5, 7], 4], -1),
            _c([[1, 3, 5, 7], 8], -1), _c([[], 1], -1), _c([[2], 2], 0),
        ),
        "When items[mid] < target, mid itself is ruled out. Move lo past it.",
        "def bsearch(items, target):\n    lo, hi = 0, len(items)\n"
        "    while lo < hi:\n        mid = (lo + hi) // 2\n"
        "        if items[mid] < target:\n            lo = mid + 1\n"
        "        else:\n            hi = mid\n"
        "    if lo < len(items) and items[lo] == target:\n        return lo\n"
        "    return -1",
    ),
)


def get(cid: int) -> Challenge | None:
    return next((c for c in CHALLENGES if c.id == cid), None)
