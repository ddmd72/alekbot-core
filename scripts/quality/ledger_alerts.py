"""Which of the weekly friction routine's four exceptions fired for a week, decided in code.

Usage: python -m scripts.quality.ledger_alerts --kpi friction_kpi.md --ledger defect_ledger.md --week YYYY-MM-DD
           [--format json|text]

Inputs are the two pipe-separated journals: the friction journal (one line per week, header `# week | ... | drag | ...`)
and the defect ledger (header `# W | date | PR | defect layer | layers | found_by | cause | ...`). Columns are found by
header name, never by position; text after the friction columns (the defect summary) is ignored. The week is a Monday (anything else exits 2). A drag or defect layer of `-` is no value: the line still
counts as present, `-` is never above 0.5 and never a layer.
The four exceptions, for week W:
- `drag`: drag above 0.5 in W and in the line before it (both lines must exist; exactly 0.5 does not fire);
- `technique`: two or more defects in W with cause `technique` found by `prod` or `owner`;
- `untested_layer`: three or more defects in W with cause `untested` and the same `defect layer` column (never the
  `layers` column, which lists every touched layer); one alert per such layer;
- `no_line`: W's friction line is missing and so is the line of the week before W.
JSON: `{"week", "alerts": [{"rule", "detail"}], "counts"}`; text: one line per fired alert, or `no exceptions`.
Exit 0 whether or not an alert fired; 2 for an unreadable or malformed file, a missing column or a bad week.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, timedelta
from typing import Any, Sequence

DRAG_LIMIT = 0.5
TECHNIQUE_MIN = 2
TECHNIQUE_FOUND_BY = ("prod", "owner")
UNTESTED_MIN = 3
NO_VALUE = "-"  # what the friction tool and the ledger write for a value that does not exist


class JournalError(Exception):
    """A journal that cannot be read: no header, a missing column, a short or unparseable line."""


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.split("|")]


def _parse_date(value: str, name: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise JournalError(f"{name}: `{value}` is not a YYYY-MM-DD date") from None


def _table(text: str, first: str, needed: Sequence[str], name: str) -> list[dict[str, str]]:
    """Rows of a journal as {column name: cell}. The header is the `# ` line whose first column is `first`."""
    header: list[str] | None = None
    rows: list[dict[str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            cells = _cells(line.lstrip("#"))
            if header is None and cells[0] == first and len(cells) > 1:
                header = cells
            continue
        if header is None:
            raise JournalError(f"{name}: a data line before the header line `# {first} | ...`")
        cells = _cells(line)
        if len(cells) < len(header):
            raise JournalError(f"{name}: a line has {len(cells)} columns, the header has {len(header)}")
        rows.append(dict(zip(header, cells)))
    if header is None:
        raise JournalError(f"{name}: no header line `# {first} | ...`")
    missing = [c for c in needed if c not in header]
    if missing:
        raise JournalError(f"{name}: missing column {', '.join(missing)}")
    for row in rows:
        _parse_date(row[first], name)
    return rows


def read_drag(text: str) -> dict[str, float]:
    """Week label -> drag, from the friction journal. `-` (a week with no src change) is None: the line exists."""
    drags: dict[str, float | None] = {}
    for row in _table(text, "week", ("drag",), "friction journal"):
        if row["drag"] == NO_VALUE:
            drags[row["week"]] = None
            continue
        try:
            drags[row["week"]] = float(row["drag"])
        except ValueError:
            raise JournalError(f"friction journal: drag `{row['drag']}` of week {row['week']} is not a number") from None
    return drags


def read_defects(text: str) -> list[dict[str, str]]:
    return _table(text, "W", ("defect layer", "found_by", "cause", "PR"), "defect ledger")


def ledger_alerts(drags: dict[str, float | None], defects: list[dict[str, str]], week: date) -> dict[str, Any]:
    label = week.isoformat()
    before = (week - timedelta(days=7)).isoformat()
    in_week = [d for d in defects if d["W"] == label]
    alerts: list[dict[str, Any]] = []

    now, prev = drags.get(label), drags.get(before)
    if now is not None and prev is not None and now > DRAG_LIMIT and prev > DRAG_LIMIT:
        alerts.append({"rule": "drag", "detail": {"drag": now, "previous_week": before,
                                                  "previous_drag": prev, "limit": DRAG_LIMIT}})

    technique = [d for d in in_week if d["cause"] == "technique" and d["found_by"] in TECHNIQUE_FOUND_BY]
    if len(technique) >= TECHNIQUE_MIN:
        alerts.append({"rule": "technique", "detail": {"count": len(technique),
                                                       "prs": [d["PR"] for d in technique]}})

    untested = Counter(d["defect layer"] for d in in_week
                       if d["cause"] == "untested" and d["defect layer"] != NO_VALUE)
    for layer, count in sorted(untested.items()):
        if count >= UNTESTED_MIN:
            alerts.append({"rule": "untested_layer", "detail": {"layer": layer, "count": count}})

    if label not in drags and before not in drags:
        alerts.append({"rule": "no_line", "detail": {"week": label, "previous_week": before}})

    return {"week": label, "alerts": alerts,
            "counts": {"defects": len(in_week), "technique_prod_or_owner": len(technique),
                       "untested_by_layer": dict(sorted(untested.items())),
                       "lines_present": [w for w in (before, label) if w in drags]}}


def to_text(report: dict[str, Any]) -> str:
    lines = []
    for alert in report["alerts"]:
        d = alert["detail"]
        if alert["rule"] == "drag":
            lines.append(f"drag: {d['drag']} in {report['week']} and {d['previous_drag']} in {d['previous_week']}, "
                         f"both above {d['limit']}")
        elif alert["rule"] == "technique":
            lines.append(f"technique: {d['count']} defects with cause technique found by prod or owner "
                         f"({', '.join(d['prs'])})")
        elif alert["rule"] == "untested_layer":
            lines.append(f"untested_layer: {d['count']} untested defects in the {d['layer']} layer")
        else:
            lines.append(f"no_line: no friction line for {d['week']} nor for {d['previous_week']}")
    return "\n".join(lines) if lines else "no exceptions"


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise JournalError(f"cannot read {path}: {exc}") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--kpi", required=True)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--week", required=True)
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args(argv)
    try:
        week = _parse_date(args.week, "--week")
        if week.weekday() != 0:
            raise JournalError(f"--week: {args.week} is not a Monday")
        report = ledger_alerts(read_drag(_read(args.kpi)), read_defects(_read(args.ledger)), week)
    except JournalError as exc:
        print(f"ledger_alerts: {exc}", file=sys.stderr)
        return 2
    print(to_text(report) if args.format == "text" else json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
