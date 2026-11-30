"""scripts/check_coverage_layers.py: per-layer branch-aware floors that only rise."""

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_coverage_layers as layers

REPO_ROOT = Path(__file__).resolve().parents[3]


def summary(statements, covered, branches=0, covered_branches=0):
    return {"summary": {"num_statements": statements, "covered_lines": covered, "num_branches": branches,
                        "covered_branches": covered_branches}}


class TestLayerOf:
    @pytest.mark.parametrize(
        "path, layer",
        [
            ("src/domain/fact.py", "src/domain"),
            ("src/domain/prompt_v3/token.py", "src/domain"),
            ("src/ports/llm_port.py", "src/ports"),
            ("src/adapters/slack/http_adapter.py", "src/adapters"),
            ("src/web/oauth_app.py", "src/web"),
            ("src/utils/logger.py", "src (other)"),
            ("src/locales/uk.py", "src (other)"),
            ("main.py", "root entry points"),
            ("relay_main.py", "root entry points"),
            ("scripts/x.py", None),
            ("src_other/x.py", None),
            ("domain/x.py", None),
        ],
    )
    def test_every_path_is_in_exactly_one_layer(self, path, layer):
        assert layers.layer_of(path) == layer


class TestAggregate:
    def test_sums_the_counts_and_never_averages_percentages(self):
        files = {
            "src/domain/a.py": summary(10, 10),                  # 100 %
            "src/domain/b.py": summary(90, 45, 20, 10),          # 52.3 % branch-aware
            "src/web/c.py": summary(4, 2, 2, 0),
            "scripts/ignored.py": summary(100, 0),
        }
        out = layers.aggregate(files)
        domain = out["src/domain"]
        assert (domain.statements, domain.branches, domain.covered_lines, domain.covered_branches) == (100, 20, 55, 10)
        assert domain.percent == pytest.approx(100 * 65 / 120)       # (55 + 10) / (100 + 20): coverage.py's formula
        assert domain.line_percent == pytest.approx(55.0)
        assert out["src/web"].percent == pytest.approx(100 * 2 / 6)
        assert out["src/ports"].percent == 100.0                     # an empty layer cannot fail

    def test_absolute_paths_are_made_repo_relative(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        out = layers.aggregate({str(tmp_path / "src/domain/a.py"): summary(10, 5)})
        assert out["src/domain"].statements == 10


class TestFloors:
    def totals(self, **measured):
        out = {name: layers.LayerTotals(statements=1000, covered_lines=1000) for name, _ in layers.LAYERS}
        for name, percent in measured.items():
            out[name.replace("_", "/", 1)] = layers.LayerTotals(statements=1000, covered_lines=int(percent * 10))
        return out

    def test_floor_to_tenth_rounds_down(self):
        assert layers.floor_to_tenth(79.299) == 79.2 and layers.floor_to_tenth(88.0) == 88.0 and layers.floor_to_tenth(91.9999) == 91.9

    def test_a_layer_below_its_floor_is_a_violation(self):
        floors = {name: 50.0 for name, _ in layers.LAYERS}
        totals = self.totals(src_web=49.9)
        violations, rises, unfloored = layers.check(totals, floors)
        assert [v.split(":")[0] for v in violations] == ["src/web"] and unfloored == []

    def test_at_the_floor_passes_and_the_rise_is_suggested_only_past_the_noise_margin(self):
        floors = {name: 100.0 for name, _ in layers.LAYERS}
        floors["src/web"] = 63.0
        floors["src/adapters"] = 60.0
        floors["src/domain"] = 60.0
        # web: 63.4 - 0.3 = 63.1, 0.1 above its floor: quiet. adapters: 60.7 gives 60.4 (still < 0.5 above): quiet.
        # domain: 61.0 gives 60.7, 0.7 above: suggested.
        totals = self.totals(src_web=63.4, src_adapters=60.7, src_domain=61.0)
        violations, rises, _ = layers.check(totals, floors)
        assert violations == []
        assert len(rises) == 1 and "src/domain" in rises[0] and "floor can rise to 60.7" in rises[0]

    def test_the_noise_margin_is_0_3_pp(self):
        assert layers.NOISE_PP == 0.3

    def test_a_layer_without_a_floor_fails_the_gate(self):
        _, _, unfloored = layers.check(self.totals(), {})
        assert len(unfloored) == len(layers.LAYERS)

    def test_the_committed_floors_name_every_layer(self):
        assert set(layers.FLOORS) == {name for name, _ in layers.LAYERS}
        assert all(0.0 < v <= 100.0 for v in layers.FLOORS.values())


class TestEntryPointsNoTestImports:
    def test_a_source_file_counts_as_all_missed(self, tmp_path, monkeypatch):
        rc = tmp_path / "rc"
        rc.write_text("[report]\nexclude_lines =\n    if __name__ == .__main__.:\n")
        monkeypatch.setattr(layers, "COVERAGERC", str(rc))
        source = tmp_path / "entry.py"
        source.write_text("import os\n\ndef f(x):\n    if x:\n        return 1\n    return 2\n\nif __name__ == '__main__':\n    f(1)\n")
        zero = layers.static_zero_totals(str(source))
        assert zero.statements == 5 and zero.covered_lines == 0 and zero.branches == 2 and zero.percent == 0.0

    def test_only_unmeasured_existing_entry_points_are_found(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        for name in ("main.py", "relay_main.py"):
            (tmp_path / name).write_text("x = 1\n")
        files = {"relay_main.py": summary(1, 1)}
        assert layers.missing_entry_points(files) == ["main.py"]


class TestMainCountsAnUnimportedEntryPoint:
    def test_a_root_entry_point_absent_from_the_json_is_added_as_zero_percent(self, monkeypatch, tmp_path, capsys):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "main.py").write_text("x = 1\n")
        (tmp_path / "relay_main.py").write_text("y = 1\n")
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps({"files": {"relay_main.py": summary(9, 9)}}))
        monkeypatch.setattr(layers, "COVERAGE_JSON", str(report))
        monkeypatch.setattr(layers, "COVERAGERC", str(tmp_path / "none"))
        layers.main()
        out = capsys.readouterr().out
        assert "main.py is imported by no test: counted as 0 %" in out
        assert "relay_main.py is imported" not in out
        root = next(line for line in out.splitlines() if line.startswith("root entry points"))
        assert root.split()[3:6] == ["10", "0", "90.0"]  # relay_main's 9 covered statements + main.py's 1 missed one


class TestScript:
    def run(self, tmp_path, files, **env):
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps({"files": files}))
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/check_coverage_layers.py")], cwd=tmp_path, capture_output=True, text=True,
            env={"COVERAGE_JSON_PATH": str(report), "PATH": "/usr/bin:/bin", "PYTHONPATH": ""},
        )

    def test_exits_zero_when_every_floor_is_met_and_prints_the_table(self, tmp_path):
        files = {f"src/{layer}/x.py": summary(100, 100) for layer in ("domain", "ports", "infrastructure", "agents", "services",
                                                                       "handlers", "adapters", "web", "composition", "utils")}
        files["relay_main.py"] = summary(100, 100)
        done = self.run(tmp_path, files)
        assert done.returncode == 0, done.stderr
        assert "branch-aware %" in done.stdout and "all 11 floors met" in done.stdout

    def test_exits_one_naming_the_layer_below_its_floor(self, tmp_path):
        files = {"src/domain/x.py": summary(100, 10)}
        done = self.run(tmp_path, files)
        assert done.returncode == 1 and "src/domain: 10.00% < floor" in done.stderr

    def test_exits_one_without_a_coverage_file(self, tmp_path):
        done = subprocess.run([sys.executable, str(REPO_ROOT / "scripts/check_coverage_layers.py")], cwd=tmp_path,
                              capture_output=True, text=True, env={"COVERAGE_JSON_PATH": str(tmp_path / "none.json")})
        assert done.returncode == 1 and "not found" in done.stderr


class TestNeverRunFile:
    """A measured file with statements and no covered line fails the gate; the layer floors' headroom would hide it."""

    def all_layers_full(self, other_missed=0):
        """Every layer fully covered; `src (other)` padded so `other_missed` uncovered units keep it above its floor.

        The padding is derived from the committed floor (halfway between it and 100 %), so a ratchet of
        FLOORS cannot push the fixture below the floor and turn these tests into floor tests.
        """
        files = {f"src/{layer}/x.py": summary(100, 100) for layer in ("domain", "ports", "infrastructure", "agents", "services",
                                                                       "handlers", "adapters", "web", "composition", "utils")}
        floor = layers.FLOORS["src (other)"]
        assert floor < 100.0                                   # a never-run file can only sit under a floor below 100 %
        target = (floor + 100.0) / 2
        covered = max(100, math.ceil(other_missed * target / (100.0 - target)) + 1)
        files["src/utils/x.py"] = summary(covered, covered)
        return files

    def test_a_never_run_file_fails_naming_it(self, tmp_path):
        files = {**self.all_layers_full(other_missed=7), "src/utils/dead.py": summary(5, 0, 2, 0)}
        assert layers.aggregate(files)["src (other)"].percent > layers.FLOORS["src (other)"]
        done = TestScript().run(tmp_path, files)
        assert done.returncode == 1 and "src/utils/dead.py: no test runs a single line" in done.stderr
        assert "< floor" not in done.stderr                    # the layer itself is above its floor

    def test_every_file_partly_run_passes(self, tmp_path):
        files = {**self.all_layers_full(other_missed=4), "src/utils/barely.py": summary(5, 1)}
        assert layers.aggregate(files)["src (other)"].percent > layers.FLOORS["src (other)"]
        done = TestScript().run(tmp_path, files)
        assert done.returncode == 0, done.stderr

    def test_a_zero_statement_file_passes(self, tmp_path):
        files = {**self.all_layers_full(), "src/domain/__init__.py": summary(0, 0)}
        done = TestScript().run(tmp_path, files)
        assert done.returncode == 0, done.stderr


class TestMissingEntryPointIsNeverRun:
    """A root entry point absent from coverage.json is a never-run file when its source has statements."""

    def run_main(self, monkeypatch, tmp_path, main_source):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "main.py").write_text(main_source)
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps({"files": {"relay_main.py": summary(9, 9)}}))
        monkeypatch.setattr(layers, "COVERAGE_JSON", str(report))
        monkeypatch.setattr(layers, "COVERAGERC", str(tmp_path / "none"))
        return layers.main()

    def test_a_missing_entry_point_with_statements_fails_naming_it(self, monkeypatch, tmp_path, capsys):
        assert self.run_main(monkeypatch, tmp_path, "x = 1\n") == 1
        assert "main.py: no test runs a single line" in capsys.readouterr().err

    def test_a_missing_entry_point_with_no_statements_passes(self, monkeypatch, tmp_path, capsys):
        assert self.run_main(monkeypatch, tmp_path, '"""Docstring only."""\n') == 0
        assert "no test runs" not in capsys.readouterr().err
