"""scripts/with_secrets.py: the cloudbuild --set-secrets parser, the override and --only rules, the .env guard.

Offline: the fetcher is injected, nothing touches Secret Manager.
"""
from pathlib import Path

import pytest

from scripts import with_secrets as ws

ROOT = Path(__file__).resolve().parents[3]

_BUILD = """
steps:
  - name: gcloud
    args:
      - "--set-secrets=SLACK_BOT_TOKEN=SLACK_BOT_TOKEN_DEV:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest"
  - name: gcloud
    args:
      - "--set-secrets=GEMINI_API_KEY=GEMINI_API_KEY:latest,XAI_API_KEY=XAI_API_KEY:3"
  - name: other
    args: ["--set-env-vars=FOO=bar"]
"""


def test_parser_unions_steps_and_keeps_renamed_secret():
    assert ws.parse_secret_mapping(_BUILD) == {
        "SLACK_BOT_TOKEN": "SLACK_BOT_TOKEN_DEV",
        "GEMINI_API_KEY": "GEMINI_API_KEY",
        "XAI_API_KEY": "XAI_API_KEY",
    }


def test_parser_refuses_a_conflicting_duplicate():
    text = '"--set-secrets=A=SECRET_ONE:latest"\n"--set-secrets=A=SECRET_TWO:latest"'
    with pytest.raises(ws.SecretMappingError, match="A maps to both"):
        ws.parse_secret_mapping(text)


def test_real_cloudbuild_mapping():
    mapping = ws.parse_secret_mapping((ROOT / "cloudbuild-dev.yaml").read_text())
    assert mapping["SLACK_BOT_TOKEN"] == "SLACK_BOT_TOKEN_DEV"
    assert mapping["GEMINI_API_KEY"] == "GEMINI_API_KEY"
    assert "KMS_CRYPTO_KEY" in mapping


def test_existing_non_empty_value_is_not_fetched_but_empty_is():
    mapping = {"A": "sa", "B": "sb", "C": "sc"}
    assert ws.select_missing(mapping, {"A": "test-value", "B": ""}) == {"B": "sb", "C": "sc"}


def test_only_limits_the_fetch():
    mapping = {"A": "sa", "B": "sb"}
    assert ws.select_missing(mapping, {}, only=["B"]) == {"B": "sb"}


def test_collect_fetches_values_and_reports_failures_by_name_only():
    def fetch(secret: str) -> str:
        if secret == "sb":
            raise PermissionError("denied: test-value")
        return f"value-of-{secret}"

    values, failures = ws.collect_secrets({"A": "sa", "B": "sb"}, fetch)
    assert values == {"A": "value-of-sa"}
    assert failures == ["sb (PermissionError)"]
    assert "test-value" not in " ".join(failures)


def test_collect_with_nothing_to_fetch_does_not_call_the_fetcher():
    def fetch(secret: str) -> str:
        raise AssertionError("must not be called")

    assert ws.collect_secrets({}, fetch) == ({}, [])


def test_env_file_guard_names_a_set_secret_key_and_ignores_the_rest():
    mapping = {"GEMINI_API_KEY": "GEMINI_API_KEY", "OAUTH_CONNECT_REDIRECT_URI": "X", "XAI_API_KEY": "XAI_API_KEY"}
    env = "\n".join([
        "GEMINI_API_KEY=test-value",
        "XAI_API_KEY=",
        "# GEMINI_API_KEY=commented",
        "OAUTH_CONNECT_REDIRECT_URI=http://localhost:8080/cb",
        "FIRESTORE_DATABASE=example-db",
        "export OTHER=1",
    ])
    assert ws.secret_keys_in_env_file(env, mapping) == ["GEMINI_API_KEY"]
    assert ws.secret_keys_in_env_file("export XAI_API_KEY=test-value", mapping) == ["XAI_API_KEY"]
    assert ws.secret_keys_in_env_file("XAI_API_KEY=\nFOO=bar", mapping) == []


def test_local_secrets_extend_the_mapping_with_their_source():
    mapping, sources = ws.merge_local_secrets({"GEMINI_API_KEY": "GEMINI_API_KEY"}, ["AMADEUS_API_KEY", "GEMINI_API_KEY"])
    assert mapping == {"GEMINI_API_KEY": "GEMINI_API_KEY", "AMADEUS_API_KEY": "AMADEUS_API_KEY"}
    assert sources == {"GEMINI_API_KEY": "cloudbuild", "AMADEUS_API_KEY": "local"}


def test_local_secret_that_cloudbuild_maps_elsewhere_is_refused():
    with pytest.raises(ws.SecretMappingError, match="SLACK_BOT_TOKEN"):
        ws.merge_local_secrets({"SLACK_BOT_TOKEN": "SLACK_BOT_TOKEN_DEV"}, ["SLACK_BOT_TOKEN"])


def test_local_secrets_value_is_parsed_as_a_name_list():
    assert ws.parse_local_secrets(" A, B ,,C") == ["A", "B", "C"]
    assert ws.parse_local_secrets("") == []


def test_local_override_swaps_only_the_source_secret_of_gemini_key():
    mapping, sources = ws.merge_local_secrets({"GEMINI_API_KEY": "GEMINI_API_KEY", "XAI_API_KEY": "XAI_API_KEY"}, [])
    mapping, sources = ws.apply_local_overrides(mapping, sources)
    assert mapping == {"GEMINI_API_KEY": "GEMINI_API_KEY_LOCAL", "XAI_API_KEY": "XAI_API_KEY"}
    assert sources["GEMINI_API_KEY"] == "local override"
    assert sources["XAI_API_KEY"] == "cloudbuild"


def test_local_override_does_not_add_a_name_the_mapping_lacks():
    mapping, _ = ws.apply_local_overrides({"A": "sa"}, {"A": "cloudbuild"})
    assert mapping == {"A": "sa"}


def test_real_mapping_resolves_gemini_key_to_the_local_secret():
    mapping, _ = ws.apply_local_overrides(
        *ws.merge_local_secrets(ws.parse_secret_mapping((ROOT / "cloudbuild-dev.yaml").read_text()), [])
    )
    assert mapping["GEMINI_API_KEY"] == "GEMINI_API_KEY_LOCAL"


def test_overridden_key_set_in_the_environment_is_not_fetched_and_only_selects_it():
    mapping, _ = ws.apply_local_overrides({"GEMINI_API_KEY": "GEMINI_API_KEY"}, {"GEMINI_API_KEY": "cloudbuild"})
    assert ws.select_missing(mapping, {"GEMINI_API_KEY": "test-value"}) == {}
    assert ws.select_missing(mapping, {}, only=["GEMINI_API_KEY"]) == {"GEMINI_API_KEY": "GEMINI_API_KEY_LOCAL"}
