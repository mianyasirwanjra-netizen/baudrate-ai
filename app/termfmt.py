"""Terminal text helpers. Everything the server prints goes through here.

Rule (see .kiro/steering/bbs-protocol.md): no line may exceed 80 columns.
"""
from __future__ import annotations

import re
import textwrap

WIDTH = 80
TEXT_WIDTH = 78
INNER = WIDTH - 2  # space between box borders

_NON_PRINTABLE = re.compile(r"[^\x20-\x7e]")


def ascii_only(text: str) -> str:
    """Tabs become 4 spaces, everything non-printable-ASCII is dropped."""
    text = text.replace("\t", "    ")
    out = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        out.append(_NON_PRINTABLE.sub("", line))
    return "\n".join(out)


def strip_markdown(text: str) -> str:
    """Remove the markdown an LLM tends to add; keep indented code."""
    text = text.replace("```python", "").replace("```py", "").replace("```", "")
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^#{1,6}\s*", "", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return text


def hard_split(line: str, width: int, cont_indent: str = "    ") -> list[str]:
    """Split a line that must keep its shape (code) at exactly `width`."""
    if len(line) <= width:
        return [line]
    out = [line[:width]]
    rest = line[width:]
    step = max(1, width - len(cont_indent))
    while rest:
        out.append(cont_indent + rest[:step])
        rest = rest[step:]
    return out


def wrap(text: str, width: int = TEXT_WIDTH) -> list[str]:
    """Wrap prose to `width`; lines indented 4+ spaces are treated as code."""
    out: list[str] = []
    for para in ascii_only(text).split("\n"):
        if not para.strip():
            out.append("")
        elif para.startswith("    "):
            out.extend(hard_split(para.rstrip(), width))
        else:
            out.extend(
                textwrap.wrap(
                    para.strip(),
                    width=width,
                    break_long_words=True,
                    break_on_hyphens=False,
                )
            )
    return out


def prefixed(prefix: str, text: str, width: int = TEXT_WIDTH) -> list[str]:
    """`SYSOP> text...` with continuation lines aligned under the text."""
    body = wrap(text, width - len(prefix))
    if not body:
        return [prefix.rstrip()]
    pad = " " * len(prefix)
    return [(prefix if i == 0 else pad) + line for i, line in enumerate(body)]


def center(text: str, width: int = WIDTH) -> str:
    return text.center(width).rstrip()


def trunc(text: str, width: int) -> str:
    return text if len(text) <= width else text[: max(0, width - 2)] + ".."


def box(title: str | None, rows: list[str], double: bool = True) -> list[str]:
    """An exactly-80-column box. Rows longer than 76 are wrapped first."""
    tl, tr, bl, br, h, v, ml, mr = (
        "╔╗╚╝═║╠╣" if double else "┌┐└┘─│├┤"
    )
    lines = [tl + h * INNER + tr]
    if title is not None:
        lines.append(v + (" " + trunc(title, INNER - 2)).ljust(INNER) + v)
        lines.append(ml + h * INNER + mr)
    for row in rows:
        for piece in hard_split(row, INNER - 2, "  ") if row else [""]:
            lines.append(v + (" " + piece).ljust(INNER) + v)
    lines.append(bl + h * INNER + br)
    return lines


def table(headers: list[str], rows: list[list[str]], widths: list[int],
          right: set[int] | None = None) -> list[str]:
    """Single-line box-drawing table. Total width = sum(widths)+3n+1."""
    right = right or set()

    def fmt(cells: list[str]) -> str:
        parts = []
        for i, c in enumerate(cells):
            c = trunc(str(c), widths[i])
            parts.append(c.rjust(widths[i]) if i in right else c.ljust(widths[i]))
        return "│ " + " │ ".join(parts) + " │"

    def rule(l: str, m: str, r: str) -> str:
        return l + m.join("─" * (w + 2) for w in widths) + r

    out = [rule("┌", "┬", "┐"), fmt(headers), rule("├", "┼", "┤")]
    out += [fmt(r) for r in rows]
    out.append(rule("└", "┴", "┘"))
    return out


def max_width(text: str) -> int:
    return max((len(line) for line in text.split("\n")), default=0)
