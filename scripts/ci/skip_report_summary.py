"""Prints the skip report (tests/plugins/skip_report.py) as a short Markdown summary for the CI step summary.

Usage: python scripts/ci/skip_report_summary.py skip-report.json [more.json ...] >> "$GITHUB_STEP_SUMMARY"
Several files (one per CI shard) are merged: outcome counts and skip counts add up. A missing or unreadable file prints a
one-line note and exits 0: the summary never decides the build. With several files, an unreadable one is left out of the merge.
"""
import json
import sys
from pathlib import Path
from typing import Dict, List


def render(report: Dict) -> str:
    outcomes = report.get("outcomes", {})
    lines = ["### Tests that ran and tests that did not", "",
             ", ".join(f"{name}: {count}" for name, count in sorted(outcomes.items())) or "no tests reported", ""]
    skipped = report.get("skipped_by_reason", {})
    if skipped:
        lines += ["| Skipped | Reason |", "|---|---|"]
        lines += [f"| {info['count']} | {reason.replace('|', '/')} |"
                  for reason, info in sorted(skipped.items(), key=lambda kv: (-kv[1]["count"], kv[0]))]
    return "\n".join(lines) + "\n"


def merge(reports: List[Dict]) -> Dict:
    """One report from several: outcome counts add up, skipped reasons add counts and join their test lists."""
    outcomes: Dict[str, int] = {}
    skipped: Dict[str, Dict] = {}
    for report in reports:
        for name, count in report.get("outcomes", {}).items():
            outcomes[name] = outcomes.get(name, 0) + count
        for reason, info in report.get("skipped_by_reason", {}).items():
            slot = skipped.setdefault(reason, {"count": 0, "tests": []})
            slot["count"] += info["count"]
            slot["tests"] = slot["tests"] + list(info.get("tests", []))
    return {"outcomes": outcomes, "skipped_by_reason": skipped}


def main(argv) -> int:
    reports = []
    for name in argv:
        try:
            reports.append(json.loads(Path(name).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    if not reports:
        print("skip report: no readable report file")
        return 0
    try:
        report = merge(reports) if len(reports) > 1 else reports[0]
        text = render(report)
    except (KeyError, TypeError, AttributeError):
        print("skip report: the file is not a skip report")
        return 0
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
