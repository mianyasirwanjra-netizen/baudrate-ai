"""Run untrusted student Python safely.

Layers: size limit -> AST allow-list (parent) -> restricted builtins in a
separate `python -I` process with a hard timeout (child). User code never
runs in the server process.
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from dataclasses import dataclass, field

MAX_CODE_CHARS = 4000
TIMEOUT_SECONDS = 3

BANNED_NAMES = {
    "exec", "eval", "compile", "open", "__import__", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "input", "breakpoint", "exit", "quit",
    "help", "memoryview", "type", "object", "super", "classmethod",
    "staticmethod", "property", "dir", "id", "print",
}


@dataclass
class Result:
    ok: bool
    message: str = ""
    failure: dict | None = None
    passed: int = 0
    total: int = 0
    extra: dict = field(default_factory=dict)


def validate(code: str, fn: str) -> str | None:
    """Return an error message, or None if the code is acceptable to run."""
    if len(code) > MAX_CODE_CHARS:
        return "CODE TOO LONG"
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        where = f" on line {exc.lineno}" if exc.lineno else ""
        return f"SyntaxError{where}: {exc.msg}"
    has_fn = False
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return "FORBIDDEN: import is not allowed in the door"
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            return "FORBIDDEN: private/dunder attributes"
        if isinstance(node, ast.Name) and (
            node.id in BANNED_NAMES or node.id.startswith("__")
        ):
            return f"FORBIDDEN: name '{node.id}'"
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and "__" in node.value:
            return "FORBIDDEN: dunder text"
        if isinstance(node, (ast.ClassDef, ast.AsyncFunctionDef, ast.Await)):
            return "FORBIDDEN: classes and async are not needed here"
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == fn:
            has_fn = True
    if not has_fn:
        return f"Define a top-level function named {fn}()"
    return None


_RUNNER = r'''
import sys, json, copy, builtins
try:
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
except Exception:
    pass
req = json.loads(sys.stdin.read())
names = ("abs all any bool dict divmod enumerate filter float int isinstance "
         "len list map max min range reversed round set sorted str sum tuple zip "
         "ord chr pow bin hex oct repr slice frozenset iter next callable "
         "ValueError ZeroDivisionError IndexError KeyError TypeError Exception "
         "StopIteration ArithmeticError AttributeError RuntimeError "
         "True False None").split()
safe = {n: getattr(builtins, n) for n in names if hasattr(builtins, n)}
sys.setrecursionlimit(400)
env = {"__builtins__": safe}
def out(obj):
    sys.stdout.write("\n@@RESULT@@" + json.dumps(obj) + "\n")
    sys.stdout.flush()
try:
    exec(compile(req["code"], "<door>", "exec"), env)
    fn = env[req["fn"]]
except BaseException as exc:
    out({"error": type(exc).__name__ + ": " + str(exc)[:120]})
    sys.exit(0)
passed = 0
for case in req["cases"]:
    try:
        got = fn(*copy.deepcopy(case["args"]))
        if isinstance(got, tuple):
            got = list(got)
    except BaseException as exc:
        out({"passed": passed, "failure": {"args": case["args"], "expected": case["expected"],
             "got": "raised " + type(exc).__name__ + ": " + str(exc)[:60]}})
        sys.exit(0)
    if got == case["expected"] and type(got) == type(case["expected"]):
        passed += 1
    else:
        try:
            shown = repr(got)[:60]
        except BaseException:
            shown = "?"
        out({"passed": passed, "failure": {"args": case["args"],
             "expected": case["expected"], "got": shown}})
        sys.exit(0)
out({"passed": passed})
'''


def run_tests(code: str, fn: str, cases: list[dict]) -> Result:
    """Validate then execute `code` against `cases` in a subprocess."""
    total = len(cases)
    problem = validate(code, fn)
    if problem:
        return Result(False, problem, total=total)
    payload = json.dumps({"code": code, "fn": fn, "cases": cases})
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _RUNNER],
            input=payload,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return Result(False, "TIMEOUT: your code ran over 3 seconds. Infinite loop?",
                      total=total)
    marker = "@@RESULT@@"
    line = next(
        (ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith(marker)), None
    )
    if line is None:
        detail = (proc.stderr.strip().splitlines() or ["no result"])[-1][:100]
        return Result(False, f"CRASHED: {detail}", total=total)
    data = json.loads(line[len(marker):])
    if "error" in data:
        return Result(False, data["error"], total=total)
    if "failure" in data:
        return Result(False, "WRONG ANSWER", failure=data["failure"],
                      passed=data["passed"], total=total)
    return Result(True, "ALL TESTS PASSED", passed=data["passed"], total=total)
