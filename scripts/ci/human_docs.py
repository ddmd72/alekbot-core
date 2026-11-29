"""Human docs: the lint, the link check and the "system grew" check of the `<!-- human-doc` pages (stdlib only).

A human page tells the ideology of the system in plain words: no code spans, repository paths, model ids or prices
outside its final `## Where to start reading` section. Its header lists, under `about:`, the repository paths it is
about; the "system grew" check requires every major unit of the tree to be named by some `about:` or `covers:` line.
Used by tests/unit/test_human_docs.py.
"""
import re
from pathlib import Path

from scripts.ci.living_docs import cover_matches

START_READING = "## Where to start reading"

_URL = re.compile(r"https?://\S+")
_LINK_TARGET = re.compile(r"\]\(([^)]*)\)")
_PATH = re.compile(r"(?<![\w/.-])(?:src|tests|scripts|docs|config|contracts|prompts_snapshot)/[\w./*-]*")
_FILE_NAME = re.compile(r"[\w-]+\.(?:py|groovy|json)\b")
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


def lint_human_page(name: str, text: str) -> list[str]:
    """`name:line: reason` for every forbidden thing outside the `## Where to start reading` section."""
    problems: list[str] = []
    in_start = False
    in_fence = False
    for number, line in enumerate(_blank_header(text).splitlines(), start=1):
        if line.startswith("## "):
            in_start = line.strip() == START_READING
        if in_start:
            continue
        if line.lstrip().startswith("```"):
            if not in_fence:
                problems.append(f"{name}:{number}: fenced code block")
            in_fence = not in_fence
            continue
        if in_fence:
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
    """`name: link 'target' - the target does not exist` for each relative link target missing on disk."""
    problems: list[str] = []
    in_fence = False
    for line in _blank_header(text).splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for raw in _LINK_TARGET.findall(line):
            target = raw.strip().split(" ", 1)[0].strip("<>")
            if not target or target.startswith("#") or re.match(r"^[a-z][a-z0-9+.-]*:", target):
                continue
            rel = target.split("#", 1)[0]
            if rel and not (page.parent / rel).exists():
                problems.append(f"{page.name}: link {target!r} - the target does not exist")
    return problems


def major_units(files: list[str]) -> list[str]:
    """The units of the system the docs must name, computed from the tracked files (sorted).

    Root entry points `*_main.py`; every `*_agent.py` under `src/agents/`; every package (a directory with an
    `__init__.py`) directly under `src/adapters/` and `src/services/` (as `dir/`); every `src/web/*_app.py`.
    """
    units: set[str] = set()
    for f in files:
        parts = f.split("/")
        if "archive" in parts or "__pycache__" in parts:
            continue
        if len(parts) == 1 and f.endswith("_main.py"):
            units.add(f)
        elif f.startswith("src/agents/") and f.endswith("_agent.py"):
            units.add(f)
        elif len(parts) == 4 and parts[:2] in (["src", "adapters"], ["src", "services"]) and parts[3] == "__init__.py":
            units.add("/".join(parts[:3]) + "/")
        elif len(parts) == 3 and parts[:2] == ["src", "web"] and f.endswith("_app.py"):
            units.add(f)
    return sorted(units)


def unnamed_units(files: list[str], lines: list[str]) -> list[str]:
    """The major units that no `about:`/`covers:` line names (same matcher as `covers:`)."""
    return [u for u in major_units(files) if not any(cover_matches(line, [u]) for line in lines)]
