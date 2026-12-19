"""scripts/quality/ledger_alerts.py: the four weekly exceptions over small invented journals."""
import json
from datetime import date

import pytest

from scripts.quality.ledger_alerts import JournalError, ledger_alerts, main, read_defects, read_drag

W = "2026-01-12"
PREV = "2026-01-05"
KPI_HEAD = "# Friction journal.\n# week | units | drag | bookkeeping\n"
LEDGER_HEAD = ("# Defect ledger.\n# W | date | PR | defect layer | layers | found_by | cause | age on main min–max d "
               "| regression test y/n | evidence | sha\n")


def kpi(pairs: dict[str, float]) -> str:
    return KPI_HEAD + "".join(f"{w} | 5 | {d} | 0.0\n" for w, d in pairs.items())


def defect(n: int, layer: str = "services", layers: str | None = None, found_by: str = "ci",
           cause: str = "untested", week: str = W) -> str:
    return (f"{week} | {week} | #{100 + n} | {layer} | {layers or layer} | {found_by} | {cause} | 1.0–1.0 | y | "
            f"a fixed delay was pinned | {n:08x}\n")


def ledger(*lines: str) -> str:
    return LEDGER_HEAD + "".join(lines)


def run(drags: dict[str, float], *lines: str, week: str = W) -> dict:
    return ledger_alerts(read_drag(kpi(drags)), read_defects(ledger(*lines)), date.fromisoformat(week))


def rules(report: dict) -> list[str]:
    return [a["rule"] for a in report["alerts"]]


def test_drag_needs_both_weeks_strictly_above_the_limit():
    assert rules(run({PREV: 0.6, W: 0.7})) == ["drag"]
    assert run({PREV: 0.6, W: 0.7})["alerts"][0]["detail"]["previous_drag"] == 0.6
    assert rules(run({PREV: 0.6, W: 0.5})) == []  # exactly 0.5 does not fire
    assert rules(run({PREV: 0.5, W: 0.9})) == []
    assert rules(run({PREV: 0.9, W: 0.4})) == []
    assert rules(run({W: 0.9})) == []  # no line before: that is the no_line question, not drag


def test_drag_is_found_by_header_name_and_the_summary_after_the_columns_is_ignored():
    text = "# week | units | bookkeeping | drag\n2026-01-05 | 5 | 0.9 | 0.6 | a summary | more\n"
    assert read_drag(text) == {"2026-01-05": 0.6}


def test_technique_needs_two_found_by_prod_or_owner():
    both = [defect(1, cause="technique", found_by="prod"), defect(2, cause="technique", found_by="owner")]
    assert rules(run({PREV: 0.1, W: 0.1}, *both)) == ["technique"]
    assert rules(run({PREV: 0.1, W: 0.1}, both[0])) == []
    assert rules(run({PREV: 0.1, W: 0.1}, both[0], defect(2, cause="technique", found_by="unknown"))) == []
    unknown = [defect(1, cause="technique", found_by="unknown"), defect(2, cause="technique", found_by="unknown")]
    assert rules(run({PREV: 0.1, W: 0.1}, *unknown)) == []
    earlier = defect(2, cause="technique", found_by="owner", week=PREV)
    assert rules(run({PREV: 0.1, W: 0.1}, both[0], earlier)) == []


def test_untested_counts_the_defect_layer_column_not_the_layers_column():
    same = [defect(n, layer="agents") for n in (1, 2, 3)]
    report = run({PREV: 0.1, W: 0.1}, *same)
    assert report["alerts"] == [{"rule": "untested_layer", "detail": {"layer": "agents", "count": 3}}]
    assert rules(run({PREV: 0.1, W: 0.1}, *same[:2])) == []
    # three untested defects with different defect layers but the same touched layers: the regression case
    mixed = [defect(1, layer="domain", layers="services"), defect(2, layer="web", layers="services"),
             defect(3, layer="adapters", layers="services")]
    assert rules(run({PREV: 0.1, W: 0.1}, *mixed)) == []
    # other causes do not count toward it
    assert rules(run({PREV: 0.1, W: 0.1}, *same[:2], defect(3, layer="agents", cause="requirement"))) == []


def test_untested_alerts_once_per_layer():
    lines = [defect(n, layer="web") for n in (1, 2, 3)] + [defect(n, layer="domain") for n in (4, 5, 6)]
    report = run({PREV: 0.1, W: 0.1}, *lines)
    assert [a["detail"]["layer"] for a in report["alerts"]] == ["domain", "web"]
    assert report["counts"]["untested_by_layer"] == {"domain": 3, "web": 3}


def test_no_line_needs_both_weeks_missing():
    assert rules(run({})) == ["no_line"]
    assert rules(run({"2025-12-29": 0.1})) == ["no_line"]
    assert rules(run({PREV: 0.1})) == []  # W missing alone is not an exception
    assert rules(run({W: 0.1})) == []


def test_json_shape_and_exit_codes(tmp_path, capsys):
    k, led = tmp_path / "k.md", tmp_path / "l.md"
    k.write_text(kpi({PREV: 0.7, W: 0.8}))
    led.write_text(ledger(*[defect(n, layer="composition") for n in (1, 2, 3)]))
    assert main(["--kpi", str(k), "--ledger", str(led), "--week", W]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["week"] == W
    assert [a["rule"] for a in out["alerts"]] == ["drag", "untested_layer"]
    assert out["counts"]["defects"] == 3

    assert main(["--kpi", str(k), "--ledger", str(led), "--week", W, "--format", "text"]) == 0
    text = capsys.readouterr().out.strip().splitlines()
    assert len(text) == 2 and text[1].startswith("untested_layer:")

    led.write_text(ledger(defect(1)))
    k.write_text(kpi({PREV: 0.1, W: 0.1}))
    assert main(["--kpi", str(k), "--ledger", str(led), "--week", W, "--format", "text"]) == 0
    assert capsys.readouterr().out.strip() == "no exceptions"


@pytest.mark.parametrize("kpi_text, ledger_text, week", [
    ("# week | units\n2026-01-05 | 5\n", ledger(), W),  # no drag column
    ("# week | drag\n2026-01-05 | lots\n", ledger(), W),  # drag not a number
    ("# week | units | drag\n2026-01-05 | 5\n", ledger(), W),  # short line
    ("2026-01-05 | 5 | 0.1\n", ledger(), W),  # no header
    (kpi({W: 0.1}), "# W | date | PR | layers\n", W),  # ledger column missing
    (kpi({W: 0.1}), LEDGER_HEAD + "not-a-date | x | #1 | web | web | ci | untested | 1 | y | e | s\n", W),
    (kpi({W: 0.1}), ledger(), "next monday"),  # bad week
])
def test_malformed_input_exits_two_with_a_message(tmp_path, capsys, kpi_text, ledger_text, week):
    k, led = tmp_path / "k.md", tmp_path / "l.md"
    k.write_text(kpi_text)
    led.write_text(ledger_text)
    assert main(["--kpi", str(k), "--ledger", str(led), "--week", week]) == 2
    assert "ledger_alerts:" in capsys.readouterr().err


def test_unreadable_file_exits_two(tmp_path, capsys):
    assert main(["--kpi", str(tmp_path / "none.md"), "--ledger", str(tmp_path / "none2.md"), "--week", W]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_empty_journal_is_a_journal_error():
    with pytest.raises(JournalError):
        read_drag("")


def test_drag_dash_is_a_present_line_that_never_fires():
    drags = read_drag(kpi({PREV: 0.9}) + f"{W} | 0 | - | 0.0\n")
    assert drags == {PREV: 0.9, W: None}
    report = ledger_alerts(drags, [], date.fromisoformat(W))
    assert rules(report) == []  # not drag, and not no_line
    only_dash = read_drag(KPI_HEAD + f"{PREV} | 0 | - | 0.0\n")
    assert rules(ledger_alerts(only_dash, [], date.fromisoformat(W))) == []  # the line before exists


def test_dash_defect_layer_is_not_a_layer():
    lines = [defect(n, layer="-") for n in (1, 2, 3)]
    report = run({PREV: 0.1, W: 0.1}, *lines)
    assert rules(report) == [] and report["counts"]["untested_by_layer"] == {}


def test_technique_filters_on_cause():
    lines = [defect(1, cause="untested", found_by="prod"), defect(2, cause="untested", found_by="owner")]
    assert rules(run({PREV: 0.1, W: 0.1}, *lines)) == []


def test_week_column_decides_not_the_date_column():
    row = f"{W} | 2026-01-14 | #101 | web | web | ci | untested | 1.0–1.0 | y | a fixed delay was pinned | 0000000a\n"
    report = run({PREV: 0.1, W: 0.1}, row * 3)
    assert report["alerts"][0]["detail"] == {"layer": "web", "count": 3}


def test_week_must_be_a_monday(tmp_path, capsys):
    k, led = tmp_path / "k.md", tmp_path / "l.md"
    k.write_text(kpi({PREV: 0.1, W: 0.1}))
    led.write_text(ledger())
    assert main(["--kpi", str(k), "--ledger", str(led), "--week", "2026-01-13"]) == 2
    assert "not a Monday" in capsys.readouterr().err
    assert main(["--kpi", str(k), "--ledger", str(led), "--week", W]) == 0
