"""scripts/contracts/models_in_use.py: the providers and models listed from the code (a fake tree, plus the real repo)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.contracts import models_in_use as miu

REPO_ROOT = Path(__file__).resolve().parents[3]

BILLING = '''
EMBEDDING_MODELS = frozenset({"gemini-embed-1"})
_PRICING_PER_MILLION_TOKENS = {
    "gemini-fast-1": {"input": 1.0},
    "claude-small-1": {"input": 1.0},
    "gpt-dead-1": {"input": 1.0},
}
OTHER = {"not a model": 1}
'''
GEMINI = '''
"""Docstring mentioning gemini-in-a-docstring and https://docs.example.org/page."""
import os
from google import genai

_MODEL = "gemini-fast-1"
URL = "https://generativelanguage.example.net/v1"
PREFIX = "gemini-"
KNOB = os.getenv("GEMINI_SMALL_MODEL", "gemini-fast-1")
'''
CLAUDE = '''
import os
FAMILY = "claude"
ID = "claude-small-1"
ID2 = "claude-new-2"
KNOB = os.environ.get("CLAUDE_BIG_MODEL")
'''
RANKER = 'MODEL = "gemini-rank-1"\n'
FIRESTORE = 'from google.cloud import firestore\nURL = "https://firestore.example.net"\n'
TWILIO = 'import twilio\nURL = "https://api.twilio.example.com"\n'


def _tree(tmp_path: Path) -> Path:
    files = {
        "src/domain/billing.py": BILLING,
        "src/adapters/gemini_adapter.py": GEMINI,
        "src/adapters/claude_adapter.py": CLAUDE,
        "src/adapters/gemini_decision_ranker_adapter.py": RANKER,
        "src/adapters/firestore_repo.py": FIRESTORE,
        "src/adapters/twilio_adapter.py": TWILIO,
        "src/adapters/gcs_store.py": 'from google.cloud import storage\nURL = "https://storage.example.net"\n',
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


def all_services_of(root: Path) -> set[str]:
    return {s["module"] for s in miu.collect_external_services(miu.load_trees(root))}


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _providers(report: dict) -> dict:
    return {p["name"]: p for p in report["providers"]}


def test_collects_models_and_groups_by_provider(tmp_path: Path) -> None:
    report = miu.build_report(_tree(tmp_path))
    prov = _providers(report)
    gemini = {m["id"]: m["where"] for m in prov["Google Gemini"]["models"]}
    assert gemini == {"gemini-fast-1": ["src/adapters/gemini_adapter.py:6", "src/adapters/gemini_adapter.py:9"]}
    assert [m["id"] for m in prov["Anthropic"]["models"]] == ["claude-new-2", "claude-small-1"]
    assert [m["id"] for m in prov[miu.DECISIONS]["models"]] == ["gemini-rank-1"]
    assert prov[miu.DECISIONS]["modules"] == ["src/adapters/gemini_decision_ranker_adapter.py"]


def test_bare_prefixes_and_docstrings_are_ignored(tmp_path: Path) -> None:
    ids = set(miu.collect_model_literals(miu.load_trees(_tree(tmp_path)))[0])
    assert "claude" not in ids and "gemini-" not in ids and "gemini-in-a-docstring" not in ids
    assert not any(miu.is_model_id(v) for v in ("gpt-", "claude", "gemini", "o30", "o3-"))
    assert all(miu.is_model_id(v) for v in ("o3", "o4-mini", "models/gemini-3-pro", "gpt-5.6", "grok-4.3"))


def test_env_knobs_with_default(tmp_path: Path) -> None:
    knobs = {k["name"]: k for k in miu.collect_env_knobs(miu.load_trees(_tree(tmp_path)))}
    assert set(knobs) == {"GEMINI_SMALL_MODEL", "CLAUDE_BIG_MODEL"}
    assert knobs["GEMINI_SMALL_MODEL"]["default"] == "gemini-fast-1"
    assert knobs["GEMINI_SMALL_MODEL"]["where"] == "src/adapters/gemini_adapter.py:9"
    assert knobs["CLAUDE_BIG_MODEL"]["default"] is None


def test_billing_models_and_cross_checks(tmp_path: Path) -> None:
    report = miu.build_report(_tree(tmp_path))
    assert report["billing_models"] == ["claude-small-1", "gemini-embed-1", "gemini-fast-1", "gpt-dead-1"]
    assert report["unpriced"] == ["claude-new-2", "gemini-rank-1"]
    assert report["priced_unused"] == ["gemini-embed-1", "gpt-dead-1"]


def test_external_services_skip_internal_storage(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    report = miu.build_report(root)
    modules = {s["module"]: s for s in report["external_services"]}
    assert set(modules) == {"src/adapters/twilio_adapter.py"}
    assert modules["src/adapters/twilio_adapter.py"]["hosts"] == ["api.twilio.example.com"]
    assert modules["src/adapters/twilio_adapter.py"]["sdks"] == ["twilio"]
    assert "src/adapters/gcs_store.py" not in all_services_of(root)
    all_services = {s["module"] for s in miu.collect_external_services(miu.load_trees(root))}
    assert "src/adapters/firestore_repo.py" not in all_services
    assert "src/adapters/gemini_adapter.py" in all_services


def test_cli_formats_and_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _tree(tmp_path)
    assert miu.main(["--root", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)["unpriced"] == ["claude-new-2", "gemini-rank-1"]
    assert miu.main(["--root", str(root), "--format", "md"]) == 0
    assert "## Google Gemini" in capsys.readouterr().out
    (root / "src/domain/billing.py").unlink()
    assert miu.main(["--root", str(root)]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert miu.main(["--root", str(empty)]) == 2


@pytest.mark.slow
def test_real_repo_lists_decisions_ranker_and_claude_knob() -> None:
    report = miu.build_report(REPO_ROOT)
    prov = _providers(report)
    services = {s["module"]: s for s in report["external_services"]}
    assert "mapstools.googleapis.com" in services["src/composition/user_agent_factory.py"]["hosts"]
    assert "logfire" in services["src/utils/telemetry.py"]["sdks"]
    assert "src/utils/safe_regex.py" not in services and "src/utils/age_stream.py" not in services
    assert any(r["where"][0].startswith("Makefile:") for r in report["rollback_targets"])
    assert "gemini-decision-2" in {m["id"] for m in prov[miu.DECISIONS]["models"]}
    assert "CLAUDE_SMALL_MODEL" in {k["name"] for k in report["env_knobs"]}


def test_models_are_read_beyond_adapters_and_knobs_from_every_src_dir(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/agents/a.py", 'M = "claude-agent-1"\n')
    _write(root, "src/composition/c.py", 'import os\nM = "gpt-comp-1"\nK = os.environ.get("X_MODEL")\n')
    _write(root, "src/utils/u.py", 'import os\nK = os.getenv("Y_MODEL", "d")\n')
    ids = set(miu.collect_model_literals(miu.load_trees(root))[0])
    assert {"claude-agent-1", "gpt-comp-1"} <= ids
    assert {"X_MODEL", "Y_MODEL"} <= {k["name"] for k in miu.collect_env_knobs(miu.load_trees(root))}


def test_config_get_and_tier_overrides_are_knobs(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/composition/k.py", 'def f(config):\n    return config.get("SOME_MODEL"), config.get("OPENAI_TIER_OVERRIDES")\n')
    knobs = {(k["name"], k["via"]) for k in miu.collect_env_knobs(miu.load_trees(root))}
    assert ("SOME_MODEL", "config.get") in knobs and ("OPENAI_TIER_OVERRIDES", "config.get") in knobs


def test_external_services_cover_composition_and_utils_with_http_and_wss(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/composition/f.py", 'URL = "https://maps.example.net/mcp"\nWS = "wss://live.example.org/stream"\n')
    _write(root, "src/utils/t.py", "import logfire\n")
    svc = {s["module"]: s for s in miu.build_report(root)["external_services"]}
    assert svc["src/composition/f.py"]["hosts"] == ["live.example.org", "maps.example.net"]
    assert svc["src/utils/t.py"]["sdks"] == ["logfire"]


def test_makefile_levers_are_rollback_targets_not_dead_rows(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    (root / "Makefile").write_text(
        "# CLAUDE_X_MODEL=gpt-comment-1 is a comment\n"
        "lever:\n\tgcloud run --update-env-vars CLAUDE_BIG_MODEL=gpt-dead-1\n"
        '\tgcloud run --update-env-vars "^@^OPENAI_TIER_OVERRIDES=eco=claude-small-1,x=gpt-lever-9"\n',
        encoding="utf-8")
    report = miu.build_report(root)
    targets = {t["id"]: t["where"] for t in report["rollback_targets"]}
    assert targets == {"gpt-dead-1": ["Makefile:3"], "claude-small-1": ["Makefile:4"], "gpt-lever-9": ["Makefile:4"]}
    assert "gpt-dead-1" not in report["priced_unused"]
    assert "gpt-lever-9" in report["unpriced"]


def test_prefix_only_literals_are_family_prefixes_not_models(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/adapters/p.py", (
        "FAMILIES = ('claude-fam-a', 'claude-fam-b')\n"
        "SUBSTR = ('claude-sub',)\n"
        "def f(m: str):\n"
        "    a = m.startswith('gpt-direct')\n"
        "    b = m.startswith(('gpt-tuple-1', 'gpt-tuple-2'))\n"
        "    c = any(w in m for w in SUBSTR)\n"
        "    return a, b, c, m.startswith(FAMILIES)\n"))
    models, prefixes = miu.collect_model_literals(miu.load_trees(root))
    fam = {"claude-fam-a", "claude-fam-b", "claude-sub", "gpt-direct", "gpt-tuple-1", "gpt-tuple-2"}
    assert fam <= set(prefixes) and not fam & set(models)
    report = miu.build_report(root)
    assert fam <= {f["id"] for f in report["family_prefixes"]}
    # a bare family word is never unpriced; a versioned id seen only as a prefix still is (fail safe)
    assert set(report["unpriced"]) & fam == {"gpt-tuple-1", "gpt-tuple-2"}


def test_a_billing_constant_counts_as_priced_and_is_used_by_name(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    billing = root / "src/domain/billing.py"
    billing.write_text(BILLING + 'IMAGE_MODEL = "grok-img-1"\nUNUSED_MODEL = "grok-old-1"\n_SET = {"gpt-set-1"}\n'
                       '_TUPLE = {("gpt-tuple-key-1", "x"): 1}\n', encoding="utf-8")
    _write(root, "src/adapters/g.py", "from src.domain.billing import IMAGE_MODEL\nM = IMAGE_MODEL\n")
    report = miu.build_report(root)
    assert {"grok-img-1", "grok-old-1", "gpt-set-1", "gpt-tuple-key-1"} <= set(report["billing_models"])
    assert "grok-img-1" not in report["unpriced"] and "grok-img-1" not in miu.collect_model_literals(miu.load_trees(root))[0]
    assert "grok-old-1" in report["priced_unused"] and "grok-img-1" not in report["priced_unused"]


def test_a_billing_only_provider_still_appears(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    (root / "src/domain/billing.py").write_text('_P = {"grok-only-1": {"input": 1.0}}\n', encoding="utf-8")
    assert "xAI" in _providers(miu.build_report(root))


def test_sites_are_sorted_by_file_then_numeric_line(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/adapters/z.py", "\n" * 8 + "A = 'gemini-sort-1'\nB = 'gemini-sort-1'\n")
    _write(root, "src/adapters/b.py", "\n" * 99 + "A = 'gemini-sort-1'\n")
    sites = miu.collect_model_literals(miu.load_trees(root))[0]["gemini-sort-1"]
    assert sites == ["src/adapters/b.py:100", "src/adapters/z.py:9", "src/adapters/z.py:10"]


def test_a_tier_map_checked_with_in_collection_keeps_its_ids_under_models(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/adapters/t.py", (
        "SUPPORTED = ('gemini-t-1', 'gemini-t-2')\n"
        "MODEL_TIERS = {'eco': 'gemini-t-1', 'pro': 'gemini-t-2'}\n"
        "def check():\n"
        "    return all(m in SUPPORTED for m in MODEL_TIERS.values())\n"))
    models, prefixes = miu.collect_model_literals(miu.load_trees(root))
    assert {"gemini-t-1", "gemini-t-2"} <= set(models) and not {"gemini-t-1", "gemini-t-2"} & set(prefixes)


def test_a_substring_test_on_a_str_parameter_makes_a_prefix(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/adapters/s.py", (
        "FAMILY_WORDS = ('claude-word',)\nTHINKING = ('claude-think',)\nOTHER = ('claude-other',)\n"
        "def f(model_name: str, names: list[str]):\n"
        "    a = any(m in model_name for m in THINKING)\n"
        "    b = any(m in names for m in OTHER)\n"
        "    return a, b\n"))
    models, prefixes = miu.collect_model_literals(miu.load_trees(root))
    assert {"claude-word", "claude-think"} <= set(prefixes) and "claude-other" in models


def test_names_match_per_assignment_not_across_the_file(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/adapters/n.py", (
        "def a(m):\n    ids = ('gpt-local-a',)\n    return m.startswith(ids)\n"
        "def b():\n    ids = ('gpt-local-b',)\n    return ids\n"))
    models, prefixes = miu.collect_model_literals(miu.load_trees(root))
    assert "gpt-local-a" in prefixes and "gpt-local-b" in models


def test_a_full_id_used_only_as_prefix_stays_unpriced_and_is_not_a_dead_row(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/adapters/q.py", '_MODEL = "gpt-fake-1"\n_BARE = "claude-bare"\n'
                                      "def f(m):\n    return m.startswith(_MODEL), m.startswith(_BARE)\n")
    report = miu.build_report(root)
    assert "gpt-fake-1" in {f["id"] for f in report["family_prefixes"]}
    assert "gpt-fake-1" in report["unpriced"] and "claude-bare" not in report["unpriced"]
    # a priced id seen only as a family prefix is still in use
    (root / "src/domain/billing.py").write_text('_P = {"gpt-fake-1": {"input": 1.0}}\n', encoding="utf-8")
    again = miu.build_report(root)
    assert "gpt-fake-1" not in again["unpriced"] and "gpt-fake-1" not in again["priced_unused"]


def test_external_services_skip_quiet_imports_scope_urls_and_server_mcp(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "src/utils/c.py", "import cryptography\nimport re2\nfrom google.cloud import logging\nimport logging\n")
    _write(root, "src/composition/scopes.py", 'S = "https://www.example.net/auth/drive.readonly"\n')
    _write(root, "src/composition/a_mcp_setup.py", "from mcp.server.fastmcp import FastMCP\n")
    _write(root, "src/adapters/mcp_client.py", "from mcp import ClientSession\n")
    modules = all_services_of(root)
    assert not modules & {"src/utils/c.py", "src/composition/scopes.py", "src/composition/a_mcp_setup.py"}
    assert "src/adapters/mcp_client.py" in modules
