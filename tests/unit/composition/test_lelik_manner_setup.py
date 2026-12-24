"""LELIK_MANNER_USERS (docs/07_deployment/README.md): whose calls follow the talk, from the deploy-only key to the agent;
and the ranking service behind POST /voice/manner."""
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml

from src.adapters.gemini_decision_ranker_adapter import GeminiDecisionRankerAdapter
from src.composition.deploy_topology import build_deploy_topology
from src.composition.lelik_manner_setup import build_lelik_manner, lelik_manner_follows
from src.composition.user_agent_factory import UserAgentFactory, _UserContext
from src.domain.user import UserBotConfig
from tests.support.model_settings import resolved

_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("knob,follows", [
    (None, False), ("", False), (" ; ", False), ("user-2", False), ("user-10", False),
    ("user-1", True), ("user-2; user-1 ;", True)])
def test_only_a_listed_users_calls_follow_the_talk(monkeypatch, knob, follows):
    if knob is None:
        monkeypatch.delenv("LELIK_MANNER_USERS", raising=False)
    else:
        monkeypatch.setenv("LELIK_MANNER_USERS", knob)
    assert lelik_manner_follows("user-1") is follows

    profile = SimpleNamespace(config=UserBotConfig(timezone="Europe/Madrid"))
    config = {"TWILIO_PHONE_NUMBER": "+15550101", "CLOUD_RUN_SERVICE_URL": "https://main.example.com"}
    factory = SimpleNamespace(
        _telephony=MagicMock(), config=config, deploy_topology=build_deploy_topology(config, MagicMock()),
        notification_service=MagicMock(), repository=MagicMock(), session_store=MagicMock())
    agent = UserAgentFactory._build_lelik(factory, "user-1", _UserContext(
        user_profile=profile, prompt_builder=MagicMock(), model_settings=resolved(profile.config)))
    assert agent._manner_follows_talk is follows


def test_the_deploy_sets_the_knob_on_the_main_service_only_default_nobody():
    build = yaml.safe_load((_ROOT / "cloudbuild-dev.yaml").read_text())
    holders = [step["args"][2] for step in build["steps"] if step.get("args", [])[:2] == ["run", "deploy"]
               and any("LELIK_MANNER_USERS=$_LELIK_MANNER_USERS" in arg for arg in step["args"])]
    assert holders == ["alek-bot-dev"]
    assert build["substitutions"]["_LELIK_MANNER_USERS"] == ""
    makefile = (_ROOT / "Makefile").read_text()
    assert re.search(r"^LELIK_MANNER_USERS_DEV \?=\s*$", makefile, re.M)
    assert "_LELIK_MANNER_USERS='$(LELIK_MANNER_USERS_DEV)'" in makefile


def test_the_service_ranks_with_a_decisions_client_of_its_own_name_and_deadline():
    store, quota = object(), object()
    app = SimpleNamespace(container=SimpleNamespace(prompt_content_store=store), quota_service=quota)
    service = build_lelik_manner(app, gemini_api_key="test-key")
    ranker = service._ranker
    assert isinstance(ranker, GeminiDecisionRankerAdapter)
    assert (ranker._agent, ranker._label, ranker._timeout_s, ranker._store) == ("lelik_manner", "LelikManner", 5.0, store)
    assert service._quota is quota


def test_without_a_gemini_key_there_is_no_service():
    assert build_lelik_manner(SimpleNamespace(), gemini_api_key=None) is None
