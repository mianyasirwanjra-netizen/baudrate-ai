"""AI SysOp brain: OpenAI / Gemini / Anthropic, with an offline fallback.

`ask()` never raises. With no LLM_API_KEY, or on any provider failure, the
deterministic knowledge base answers so the app works 100% offline.
"""
from __future__ import annotations

import os
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from . import termfmt

MAX_ANSWER_CHARS = 1200
RATE_LIMIT_CALLS = 20
RATE_LIMIT_WINDOW = 300

SYSTEM_PROMPT = (
    "You are SYSOP, the friendly, slightly dry system operator of a 1990s "
    "dial-up BBS that is now an AI study and code forum. Answer the caller's "
    "coding or study question in at most 10 short lines of PLAIN TEXT: no "
    "markdown, no emoji, no tables, lines under 70 characters. Indent code "
    "by 4 spaces. Give one concrete example and one gotcha. Never claim to "
    "be human."
)
QUIZ_SUFFIX = (
    " After the answer, add exactly two final lines: 'QUIZ: <one short "
    "question testing the idea>' and 'KEY: <2-4 lowercase keywords of a "
    "correct answer, comma separated>'."
)


@dataclass
class Answer:
    text: str
    quiz: str | None = None
    keys: list[str] = field(default_factory=list)
    source: str = "offline-kb"


# ------------------------------------------------------------ rate limiting
_calls: dict[str, deque] = defaultdict(deque)


def _allowed(client: str) -> bool:
    now = time.time()
    q = _calls[client]
    while q and q[0] < now - RATE_LIMIT_WINDOW:
        q.popleft()
    if len(q) >= RATE_LIMIT_CALLS:
        return False
    q.append(now)
    return True


# ---------------------------------------------------------------- providers
def provider() -> str | None:
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        return None
    forced = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if forced in {"openai", "gemini", "anthropic"}:
        return forced
    if key.startswith("sk-ant-"):
        return "anthropic"
    if key.startswith("AIza"):
        return "gemini"
    return "openai"


def _call_provider(prov: str, system: str, user: str) -> str:
    import httpx  # imported lazily so offline mode has no hard dependency

    key = os.environ["LLM_API_KEY"].strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    timeout = float(os.environ.get("LLM_TIMEOUT", "12"))
    if prov == "openai":
        base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        r = httpx.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model or "gpt-4o-mini",
                "max_tokens": 450,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    if prov == "anthropic":
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            json={
                "model": model or "claude-3-5-haiku-latest",
                "max_tokens": 450,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["content"][0]["text"]
    # gemini
    name = model or "gemini-2.0-flash"
    r = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"maxOutputTokens": 450},
        },
        timeout=timeout,
    )
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def _parse_llm(raw: str, want_quiz: bool) -> Answer:
    text = termfmt.ascii_only(termfmt.strip_markdown(raw)).strip()
    quiz = None
    keys: list[str] = []
    kept = []
    for line in text.split("\n"):
        m = re.match(r"\s*QUIZ\s*:\s*(.+)", line, re.I)
        k = re.match(r"\s*KEY\s*:\s*(.+)", line, re.I)
        if m:
            quiz = m.group(1).strip()
        elif k:
            keys = [w.strip().lower() for w in k.group(1).split(",") if w.strip()]
        else:
            kept.append(line)
    body = "\n".join(kept).strip()[:MAX_ANSWER_CHARS]
    if want_quiz and not quiz:
        quiz = "In one sentence, what is the main idea from the answer above?"
    return Answer(body, quiz if want_quiz else None, keys if want_quiz else [], "llm")


# ------------------------------------------------------------------ offline
KB = [
    (("list", "tuple", "mutable", "immutable", "append"),
     "Lists are mutable, tuples are not. A function that gets a list can change "
     "the caller's copy. Gotcha: items2 = items only copies the reference, use "
     "list(items) for a real copy.",
     "Which built-in makes a shallow copy of a list: list(items) or items2 = items?",
     ["list(", "list(items)", "list", "slice"]),
    (("dict", "hash", "hashmap", "dictionary", "key"),
     "A dict maps keys to values with O(1) average lookup via hashing. Keys "
     "must be hashable (str, int, tuple), lists are not. Use d.get(k, default) "
     "to avoid KeyError.",
     "Which method returns a default instead of raising KeyError on a missing key?",
     ["get", ".get", "d.get"]),
    (("recursion", "recursive", "base case", "stack overflow"),
     "Recursion solves a problem by calling itself on a smaller one. Every "
     "recursive function needs a base case or it never stops (RecursionError).\n"
     "    def fact(n):\n        return 1 if n <= 1 else n * fact(n - 1)",
     "What do you call the condition that stops a recursion?",
     ["base case", "base", "terminating", "stop condition"]),
    (("big-o", "big o", "complexity", "time complexity", "o(n"),
     "Big-O describes how runtime grows with input size n. A single loop is "
     "O(n), nested loops O(n^2), binary search O(log n). Ignore constants, "
     "keep the dominant term.",
     "What is the Big-O of two nested loops over n items?",
     ["n^2", "n2", "n squared", "quadratic", "n**2"]),
    (("binary search", "bsearch", "sorted"),
     "Binary search halves a sorted range each step: O(log n). Keep lo and hi, "
     "look at mid, then move a bound PAST mid (mid + 1). Forgetting the +1 "
     "causes the classic infinite loop.",
     "Binary search needs its input to be in what state?",
     ["sorted", "order", "ordered"]),
    (("sort", "sorting", "quicksort", "mergesort", "bubble"),
     "sorted(x) returns a new list, x.sort() sorts in place. Python uses "
     "Timsort: O(n log n) worst case, stable. Use key= for custom order, "
     "e.g. sorted(words, key=len).",
     "Which keyword argument customizes the sort order in sorted()?",
     ["key", "key="]),
    (("stack", "queue", "deque", "fifo", "lifo"),
     "A stack is last-in-first-out (undo, recursion). A queue is first-in-"
     "first-out (BFS, scheduling). In Python use a list as a stack and "
     "collections.deque as a queue, since list.pop(0) is O(n).",
     "Which structure is first-in, first-out?",
     ["queue", "fifo"]),
    (("linked list", "node", "pointer"),
     "A linked list stores nodes that each point to the next. Insert at the "
     "head is O(1), but reaching item k costs O(k). Gotcha: always handle the "
     "empty list and the last node.",
     "What is the cost of inserting at the head of a linked list?",
     ["o(1)", "constant", "1"]),
    (("tree", "bst", "graph", "bfs", "dfs", "traversal"),
     "BFS visits level by level using a queue. DFS dives deep using a stack "
     "or recursion. Both are O(V+E) on a graph. Track visited nodes or cycles "
     "will loop you forever.",
     "Which traversal uses a queue: BFS or DFS?",
     ["bfs", "breadth"]),
    (("decorator", "wraps", "@"),
     "A decorator is a function that takes a function and returns a new one. "
     "@deco above def f is shorthand for f = deco(f). Use functools.wraps to "
     "keep the original name and docstring.",
     "What does @deco above def f() expand to?",
     ["f = deco(f)", "deco(f)"]),
    (("generator", "yield", "iterator", "lazy"),
     "A generator uses yield to produce values one at a time, so it never "
     "builds the whole list in memory.\n    def count(n):\n        for i in range(n):\n            yield i",
     "Which keyword turns a function into a generator?",
     ["yield"]),
    (("comprehension", "list comp", "listcomp"),
     "A list comprehension builds a list in one expression: [x*x for x in "
     "nums if x > 0]. Read it as: value, loop, optional filter. If it gets "
     "hard to read, use a normal loop.",
     "In [x*x for x in nums if x > 0], what does the 'if' part do?",
     ["filter", "filters", "condition"]),
    (("exception", "try", "except", "error handling", "raise"),
     "Use try/except to handle expected errors. Catch the narrowest type "
     "(except ValueError), never a bare except. finally always runs, "
     "useful for cleanup.",
     "Which block runs whether or not an exception happened?",
     ["finally"]),
    (("class", "oop", "object", "inheritance", "self", "__init__"),
     "A class bundles data and methods. __init__ sets up a new instance and "
     "self is that instance. Prefer composition over deep inheritance.",
     "What is the conventional name of the first parameter of a method?",
     ["self"]),
    (("memo", "dynamic programming", "dp", "fibonacci", "cache"),
     "Dynamic programming stores answers to overlapping subproblems. Add "
     "@functools.lru_cache to a recursive fib and it drops from O(2^n) to "
     "O(n).",
     "What technique stores results of repeated subcalls to avoid recomputing?",
     ["memo", "cache", "caching", "memoization"]),
    (("exam", "study", "cram", "revision", "finals", "test", "focus", "procrastin"),
     "Triage first: list topics by weight and weakness. Study in 50 minute "
     "blocks with 10 minute breaks. Practice problems beat rereading. Review "
     "at 1, 3 and 7 days. Sleep before the exam, not instead of it.",
     "Which works better for memory: rereading notes or practice questions?",
     ["practice", "questions", "problems", "testing", "retrieval"]),
    (("venv", "pip", "virtualenv", "environment", "install"),
     "A virtual environment isolates a project's packages. Create it with "
     "python -m venv .venv, activate it, then pip install -r requirements.txt. "
     "Never install into the system Python.",
     "Which command creates a virtual environment?",
     ["venv", "python -m venv"]),
    (("api", "http", "request", "fastapi", "flask", "json"),
     "An API call is an HTTP request that returns data, usually JSON. Always "
     "set a timeout, check the status code, and keep secrets in env vars, "
     "not in code.",
     "Where should an API key live: in the source code or an env var?",
     ["env", "environment"]),
    (("machine learning", "ml", "ai", "neural", "model", "llm", "prompt", "gpt"),
     "A model learns patterns from data. Split data into train and test sets "
     "so you measure it on examples it has never seen. For LLMs, clear "
     "prompts with examples beat clever tricks.",
     "Why do we hold out a test set?",
     ["unseen", "overfit", "generalize", "never seen", "evaluate"]),
]

_GREETING = re.compile(r"^(hi|hello|hey|yo|sup|greetings)\b", re.I)
_DEFAULT_QUIZ = (
    "Name one thing you will test in your own code in the next ten minutes.",
    [],
)


def _tokens(text: str) -> str:
    t = re.sub(r"[^a-z0-9_+\-@^()\.]+", " ", text.lower())
    t = re.sub(r"\.(?=\s|$)", "", t)
    return " " + t + " "


def offline_answer(question: str, want_quiz: bool = True) -> Answer:
    q = _tokens(question)
    best, best_score = None, 0
    for entry in KB:
        score = sum(
            2 if (" " + k + " ") in q else (1 if len(k) >= 5 and k in q else 0)
            for k in entry[0]
        )
        if score > best_score:
            best, best_score = entry, score
    if best is not None:
        _, text, quiz, keys = best
        return Answer(text, quiz if want_quiz else None,
                      keys if want_quiz else [], "offline-kb")
    if _GREETING.match(question.strip()):
        text = ("Welcome aboard. Ask me about Python, data structures, "
                "algorithms or how to study. Keep questions short and I will "
                "keep answers shorter.")
    else:
        text = ("Line noise on that one, my offline index has no match. "
                "Try naming the topic (list, dict, recursion, Big-O, sorting, "
                "stack, BFS, decorators, exams). Tip: paste the error message "
                "and the one line that fails.")
    quiz, keys = _DEFAULT_QUIZ
    return Answer(text, quiz if want_quiz else None, keys if want_quiz else [],
                  "offline-kb")


def ask(question: str, quiz: bool = True, client: str = "anon") -> Answer:
    """Answer a question. Never raises."""
    question = termfmt.ascii_only(question).strip()[:1500]
    prov = provider()
    if prov and _allowed(client):
        try:
            system = SYSTEM_PROMPT + (QUIZ_SUFFIX if quiz else "")
            ans = _parse_llm(_call_provider(prov, system, question), quiz)
            if ans.text:
                return ans
        except Exception:  # noqa: BLE001 - any failure falls back to offline
            pass
    return offline_answer(question, quiz)


def grade(quiz_keys: list[str], reply: str) -> bool:
    text = reply.lower()
    return any(k and k.lower() in text for k in quiz_keys)
