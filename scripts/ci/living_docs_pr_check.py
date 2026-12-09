"""PR check: a change to code a living doc covers changes that doc, or says why not.

Usage: PR_BODY=... python -m scripts.ci.living_docs_pr_check --base origin/main
For every living doc whose `covers:` match a changed file, the doc itself is in the change list or the PR body has
the line `Docs not affected: <doc path> — <reason>` (separator `—`, `–` or `-`). Contract:
docs/04_solution_strategy/decisions/living_docs_contract.md.
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from src.domain.user_guide import SECTION_IDS
from scripts.ci.living_docs import (
    cover_matches,
    effective_covers,
    human_docs,
    living_docs,
    parse_header,
    tracked_files,
)

_NOT_AFFECTED = re.compile(r"^\s*Docs not affected:\s*(\S+)\s+[—–-]\s*(.*)$")
_HUMAN_DOCS_LINE = re.compile(r"^Human docs:\s*(.*)$", re.MULTILINE)
_NONE_REASON = re.compile(r"^none\s+[—–-]\s*(\S.*)$")
_USER_GUIDE_LINE = re.compile(r"^User guide:\s*(.*)$", re.MULTILINE)
USER_GUIDE_EN = "src/locales/user_guide/en.py"
DECISIONS_DIR = "docs/04_solution_strategy/decisions/"


def missing_doc_lines(changed: list[str], body: str, docs: dict[str, list[str]], tracked: list[str]) -> list[str]:
    """Paste-ready `Docs not affected:` lines for each affected doc that is neither changed nor excused in `body`.

    A changed path matches a cover like `cover_matches` does, against the change list itself, so a deleted file still
    counts. `tracked` is accepted for the caller's symmetry with the other checks and is not needed here.
    """
    excused = {
        m.group(1) for m in (_NOT_AFFECTED.match(line) for line in body.splitlines()) if m and m.group(2).strip()
    }
    missing: list[str] = []
    for doc in sorted(docs):
        if doc in changed or doc in excused:
            continue
        if any(cover_matches(c, changed) for c in effective_covers(docs[doc])):
            missing.append(f"Docs not affected: {doc} — <why>")
    return missing


def parse_human_docs_line(text: str) -> tuple[str, list[str]] | None:
    """The record's `Human docs:` line: ("none", [reason]), ("paths", [path, ...]) or None when absent or empty."""
    m = _HUMAN_DOCS_LINE.search(text)
    if m is None:
        return None
    value = m.group(1).strip()
    none = _NONE_REASON.match(value)
    if none:
        return "none", [none.group(1).strip()]
    paths = [p.strip().strip("`") for p in value.split(",") if p.strip().strip("`")]
    return ("paths", paths) if paths and value != "none" else None


def human_docs_line_problems(name: str, text: str, human_pages: set[str]) -> list[str]:
    """Problems of one record's `Human docs:` line against the set of human-doc pages (no changed-in-PR rule)."""
    parsed = parse_human_docs_line(text)
    if parsed is None:
        return [f"{name}: needs a line `Human docs: none — <reason>` or `Human docs: <human page>[, <human page>]`"]
    kind, values = parsed
    if kind == "none":
        return []
    return [f"{name}: Human docs names {p}, which is not an existing human-doc page" for p in values
            if p not in human_pages]


def parse_user_guide_line(text: str) -> tuple[str, list[str]] | None:
    """The record's `User guide:` line: ("none", [reason]), ("sections", [id, ...]) or None when absent or empty."""
    m = _USER_GUIDE_LINE.search(text)
    if m is None:
        return None
    value = m.group(1).strip()
    none = _NONE_REASON.match(value)
    if none:
        return "none", [none.group(1).strip()]
    ids = [p.strip().strip("`") for p in value.split(",") if p.strip().strip("`")]
    return ("sections", ids) if ids and value != "none" else None


def user_guide_line_problems(name: str, text: str, changed: list[str]) -> list[str]:
    """Problems of one record's `User guide:` line: present, ids are guide sections, en.py changes when ids are named."""
    parsed = parse_user_guide_line(text)
    if parsed is None:
        return [f"{name}: needs a line `User guide: none — <reason>` or `User guide: <section id>[, <section id>]`"]
    kind, values = parsed
    if kind == "none":
        return []
    unknown = [v for v in values if v not in SECTION_IDS]
    if unknown:
        return [f"{name}: User guide names {v}, which is not a guide section ({', '.join(SECTION_IDS)})"
                for v in unknown]
    if USER_GUIDE_EN not in changed:
        return [f"{name}: User guide names {', '.join(values)}, but {USER_GUIDE_EN} does not change in this PR"]
    return []


def decision_record_problems(
    added: list[str], changed: list[str], texts: dict[str, str], human_pages: set[str]
) -> list[str]:
    """For each decision record added by the PR: a valid `Human docs:` line whose named pages change in the PR."""
    problems: list[str] = []
    for record in sorted(a for a in added if a.startswith(DECISIONS_DIR) and a.endswith(".md")):
        found = human_docs_line_problems(record, texts.get(record, ""), human_pages)
        problems += found
        parsed = parse_human_docs_line(texts.get(record, ""))
        if not found and parsed is not None and parsed[0] == "paths":
            problems += [f"{record}: Human docs names {p}, which this PR does not change" for p in parsed[1]
                         if p not in changed]
    return problems


def user_guide_problems(added: list[str], changed: list[str], texts: dict[str, str]) -> list[str]:
    """For each decision record added by the PR: a valid `User guide:` line."""
    problems: list[str] = []
    for record in sorted(a for a in added if a.startswith(DECISIONS_DIR) and a.endswith(".md")):
        problems += user_guide_line_problems(record, texts.get(record, ""), changed)
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    status = subprocess.run(
        ["git", "diff", "--name-status", "--no-renames", f"{args.base}...HEAD"],
        cwd=root, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    entries = [line.split("\t", 1) for line in status if "\t" in line]
    changed = [path for _, path in entries]
    added = [path for code, path in entries if code == "A"]
    docs: dict[str, list[str]] = {}
    for path in living_docs(root):
        parsed = parse_header(path.read_text(encoding="utf-8"))
        if parsed is not None:
            docs[path.relative_to(root).as_posix()] = parsed[0]
    missing = missing_doc_lines(changed, os.environ.get("PR_BODY", ""), docs, tracked_files(root))
    texts = {a: (root / a).read_text(encoding="utf-8") for a in added if (root / a).is_file()}
    pages = {p.relative_to(root).as_posix() for p in human_docs(root)}
    record_problems = decision_record_problems(added, changed, texts, pages) + user_guide_problems(
        added, changed, texts
    )
    if missing:
        print("\n".join(missing))
        print(
            "A PR that changes code a living doc covers must change that doc or carry the line above in its"
            " description (docs/04_solution_strategy/decisions/living_docs_contract.md)."
        )
    if record_problems:
        print("\n".join(record_problems))
        print("A new decision record names the human page it touches and that page changes in the same PR, and carries a"
            " `User guide: none — <reason>` or `User guide: <section id>` line (en.py changes when sections are named).")
    return 1 if missing or record_problems else 0


if __name__ == "__main__":
    sys.exit(main())
