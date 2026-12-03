"""Human docs: the lint, the link check and the "system grew" check of the `<!-- human-doc` pages (stdlib only).

A human page tells the ideology of the system in plain words: no code spans, repository paths, model ids or prices
outside its final `## Where to start reading` section. Its header lists, under `about:`, the repository paths it is
about; the "system grew" check requires every major unit of the tree to be named by some human page's `about:` line.
Used by tests/unit/test_human_docs.py.
"""
import re
from collections.abc import Iterator
from pathlib import Path

from scripts.ci.living_docs import cover_matches

START_READING = "## Where to start reading"

_URL = re.compile(r"https?://\S+")
_LINK_TARGET = re.compile(r"\]\(([^)]*)\)")
_LINK_DEFINITION = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(\S+)")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_SECTION_HEADING = re.compile(r"^#{1,2}\s")
_PATH = re.compile(r"(?<![\w-])(?:src|tests|scripts|docs|config|contracts|prompts_snapshot)/[\w./*-]*")
_FILE_NAME = re.compile(r"(?:\*|[\w-]+)\.(?:py|groovy|json)\b")
_MODEL = re.compile(
    r"\b(?:gpt-\d|claude-\w|gemini-\d|grok-\d|(?:opus|sonnet|haiku|fable)[ -]?v?\d)", re.IGNORECASE
)
_PRICE = re.compile(r"[$€]\s?\d|\d\s?[$€]|\b(?:USD|EUR)\s?\d|\d\s?(?:USD|EUR)\b")


def _blank_header(text: str) -> str:
    """The text with the leading `<!-- ... -->` header replaced by empty lines (line numbers stay)."""
    end = text.find("-->")
    if not text.startswith("<!--") or end == -1:
        return text
    return "\n" * text[:end + 3].count("\n") + text[end + 3:]


def _outside_fences(text: str) -> Iterator[tuple[int, str, bool]]:
    """(line number, line, opens a fence) for every line not inside a fenced block (backtick or tilde fences)."""
    fence: str | None = None
    for number, line in enumerate(_blank_header(text).splitlines(), start=1):
        opener = _FENCE.match(line)
        if fence is not None:
            if opener and opener.group(1)[0] == fence[0] and len(opener.group(1)) >= len(fence):
                fence = None
            continue
        if opener:
            fence = opener.group(1)
        yield number, line, opener is not None


def lint_human_page(name: str, text: str) -> list[str]:
    """`name:line: reason` for every forbidden thing outside the `## Where to start reading` section.

    The section runs to the next first- or second-level heading outside a fenced block, or to the end.
    """
    problems: list[str] = []
    in_start = False
    for number, line, opens_fence in _outside_fences(text):
        if _SECTION_HEADING.match(line):
            in_start = line.strip() == START_READING
        if in_start:
            continue
        if opens_fence:
            problems.append(f"{name}:{number}: fenced code block")
            continue
        prose = _LINK_TARGET.sub("]()", _URL.sub("", line))
        if "`" in prose:
            problems.append(f"{name}:{number}: inline code span")
        if _PATH.search(prose) or _FILE_NAME.search(prose):
            problems.append(f"{name}:{number}: repository path or code file name")
        if _MODEL.search(prose):
            problems.append(f"{name}:{number}: model id")
        if _PRICE.search(prose):
            problems.append(f"{name}:{number}: price")
    return problems


def broken_links(page: Path, text: str) -> list[str]:
    """`name: link 'target' - the target does not exist` for each relative link target missing on disk.

    Inline links and images `](target)` and reference definitions `[label]: target` are both checked.
    """
    problems: list[str] = []
    for _, line, opens_fence in _outside_fences(text):
        if opens_fence:
            continue
        definition = _LINK_DEFINITION.match(line)
        for raw in _LINK_TARGET.findall(line) + ([definition.group(1)] if definition else []):
            target = raw.strip().split(" ", 1)[0].strip("<>")
            if not target or target.startswith("#") or re.match(r"^[a-z][a-z0-9+.-]*:", target):
                continue
            rel = target.split("#", 1)[0]
            if rel and not (page.parent / rel).exists():
                problems.append(f"{page.name}: link {target!r} - the target does not exist")
    return problems


def major_units(files: list[str]) -> list[str]:
    """The units of the system the docs must name, computed from the tracked files (sorted).

    Root entry points `main.py` and `*_main.py`; every `*_agent.py` under `src/agents/`; every package (a directory with an
    `__init__.py`) directly under `src/adapters/` and `src/services/` (as `dir/`); every `src/web/*_app.py`.
    """
    units: set[str] = set()
    for f in files:
        parts = f.split("/")
        if "archive" in parts or "__pycache__" in parts:
            continue
        if len(parts) == 1 and (f == "main.py" or f.endswith("_main.py")):
            units.add(f)
        elif f.startswith("src/agents/") and f.endswith("_agent.py"):
            units.add(f)
        elif len(parts) == 4 and parts[:2] in (["src", "adapters"], ["src", "services"]) and parts[3] == "__init__.py":
            units.add("/".join(parts[:3]) + "/")
        elif len(parts) == 3 and parts[:2] == ["src", "web"] and f.endswith("_app.py"):
            units.add(f)
    return sorted(units)


def unnamed_units(files: list[str], lines: list[str]) -> list[str]:
    """The major units that none of `lines` names (the `about:` lines of human pages; same matcher as `covers:`)."""
    return [u for u in major_units(files) if not any(cover_matches(line, [u]) for line in lines)]
