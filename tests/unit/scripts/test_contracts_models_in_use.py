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
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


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
    ids = set(miu.collect_model_literals(_tree(tmp_path)))
    assert "claude" not in ids and "gemini-" not in ids and "gemini-in-a-docstring" not in ids
    assert not any(miu.is_model_id(v) for v in ("gpt-", "claude", "gemini", "o30", "o3-"))
    assert all(miu.is_model_id(v) for v in ("o3", "o4-mini", "models/gemini-3-pro", "gpt-5.6", "grok-4.3"))


def test_env_knobs_with_default(tmp_path: Path) -> None:
    knobs = {k["name"]: k for k in miu.collect_env_knobs(_tree(tmp_path))}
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
    all_services = {s["module"] for s in miu.collect_adapter_services(root)}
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


def test_real_repo_lists_decisions_ranker_and_claude_knob() -> None:
    report = miu.build_report(REPO_ROOT)
    prov = _providers(report)
    assert "gemini-decision-1" in {m["id"] for m in prov[miu.DECISIONS]["models"]}
    assert "CLAUDE_SMALL_MODEL" in {k["name"] for k in report["env_knobs"]}
