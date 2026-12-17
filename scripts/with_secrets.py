#!/usr/bin/env python3
"""Run a command with the deployed secrets in its environment, the way Cloud Run injects them.

Usage: python scripts/with_secrets.py [--only K1,K2] [--strict] -- <command> [args...]
       python scripts/with_secrets.py --list
       python scripts/with_secrets.py --check-env-file .env

No secret lives in the local `.env`. Cloud Run gets its secrets from the `--set-secrets=ENV=SECRET:latest,...` lines of
`cloudbuild-dev.yaml`; this launcher reads the same lines (plus the names in the config key LOCAL_SECRETS: secrets only
local tools need, no service mounts them; env name = secret name; then LOCAL_SECRET_OVERRIDES swaps the source secret of
an ENV name for local runs: GEMINI_API_KEY -> the dev project's GEMINI_API_KEY_LOCAL), fetches each secret's `latest`
version with the caller's
Application Default Credentials from the project in GOOGLE_CLOUD_PROJECT (environment, else the repo `.env`), adds the
values to the environment and `exec`s the command. A new secret is a Secret Manager secret plus a `--set-secrets` entry,
never a `.env` line.

Rules: a variable already set and non-empty in the environment is never overwritten (an explicit override wins); an
unreadable secret prints its NAME and the error class to stderr and the launch continues without it (the app's own
required-config check decides) unless `--strict`; no value is ever printed.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLOUDBUILD = ROOT / "cloudbuild-dev.yaml"

_SET_SECRETS = re.compile(r"--set-secrets=([^\s\"']+)")
_ENV_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")

Fetcher = Callable[[str], str]


# A mapped key that is a local config value, not a secret: `.env` may set it (a localhost callback; the deployed secret
# holds the production URI).
LOCAL_CONFIG_KEYS = frozenset({"OAUTH_CONNECT_REDIRECT_URI"})


# ENV name -> the secret a local run reads instead of the deployed one: local runs use the dev project's Gemini key,
# never the production one.
LOCAL_SECRET_OVERRIDES = {"GEMINI_API_KEY": "GEMINI_API_KEY_LOCAL"}


class SecretMappingError(ValueError):
    """The same ENV name maps to two different secrets."""


def parse_secret_mapping(cloudbuild_text: str) -> dict[str, str]:
    """ENV name -> secret name, the union of every `--set-secrets=` value in the text (pure, no I/O)."""
    mapping: dict[str, str] = {}
    for value in _SET_SECRETS.findall(cloudbuild_text):
        for pair in value.split(","):
            env_name, _, target = pair.partition("=")
            secret = target.split(":", 1)[0]
            if not env_name or not secret:
                raise SecretMappingError(f"malformed --set-secrets entry: {pair!r}")
            if mapping.setdefault(env_name, secret) != secret:
                raise SecretMappingError(
                    f"{env_name} maps to both {mapping[env_name]} and {secret} in cloudbuild-dev.yaml"
                )
    return mapping


def merge_local_secrets(cloudbuild: Mapping[str, str], local_names: Iterable[str]) -> tuple[dict[str, str], dict[str, str]]:
    """(mapping, source by ENV name): the cloudbuild mapping plus the LOCAL_SECRETS names (env name = secret name).

    A name in both sources must map to the same secret, else `SecretMappingError`."""
    mapping = dict(cloudbuild)
    sources = dict.fromkeys(cloudbuild, "cloudbuild")
    for name in local_names:
        if name in mapping and mapping[name] != name:
            raise SecretMappingError(
                f"{name} is in LOCAL_SECRETS but cloudbuild-dev.yaml maps it to {mapping[name]}"
            )
        if name not in mapping:
            mapping[name] = name
            sources[name] = "local"
    return mapping, sources


def apply_local_overrides(mapping: Mapping[str, str], sources: Mapping[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """(mapping, sources) with `LOCAL_SECRET_OVERRIDES` applied: the ENV name stays, only its source secret changes."""
    new_mapping = dict(mapping)
    new_sources = dict(sources)
    for env_name, secret in LOCAL_SECRET_OVERRIDES.items():
        if env_name in new_mapping:
            new_mapping[env_name] = secret
            new_sources[env_name] = "local override"
    return new_mapping, new_sources


def parse_local_secrets(value: str) -> list[str]:
    """The names in a LOCAL_SECRETS value (comma list, blanks ignored)."""
    return [n.strip() for n in value.split(",") if n.strip()]


def select_missing(
    mapping: Mapping[str, str], environ: Mapping[str, str], only: Iterable[str] | None = None
) -> dict[str, str]:
    """The ENV -> secret pairs to fetch: limited by `only`, minus names already set and non-empty in `environ`."""
    wanted = set(only) if only is not None else None
    return {
        env_name: secret
        for env_name, secret in mapping.items()
        if (wanted is None or env_name in wanted) and not environ.get(env_name)
    }


def collect_secrets(
    to_fetch: Mapping[str, str], fetch: Fetcher, *, workers: int = 16
) -> tuple[dict[str, str], list[str]]:
    """Fetch every secret concurrently. Returns (values by ENV name, failure lines naming the secret, never a value)."""
    values: dict[str, str] = {}
    failures: list[str] = []
    if not to_fetch:
        return values, failures

    def one(item: tuple[str, str]) -> tuple[str, str | None, str | None]:
        env_name, secret = item
        try:
            return env_name, fetch(secret), None
        except Exception as exc:  # noqa: BLE001 - reported by class name, the launch decides
            return env_name, None, f"{secret} ({type(exc).__name__})"

    with ThreadPoolExecutor(max_workers=min(workers, len(to_fetch))) as pool:
        for env_name, value, error in pool.map(one, sorted(to_fetch.items())):
            if error is not None:
                failures.append(error)
            elif value is not None:
                values[env_name] = value
    return values, failures


def secret_keys_in_env_file(env_text: str, mapping: Mapping[str, str]) -> list[str]:
    """Keys of `mapping` that `.env` text sets to a non-empty value (an empty placeholder is fine), sorted.

    `LOCAL_CONFIG_KEYS` are exempt: a local value for them is configuration."""
    found = set()
    for line in env_text.splitlines():
        match = _ENV_LINE.match(line)
        if match and not line.lstrip().startswith("#") and match.group(2) and match.group(1) in mapping and match.group(1) not in LOCAL_CONFIG_KEYS:
            found.add(match.group(1))
    return sorted(found)


def _config_value(key: str, environ: Mapping[str, str]) -> str:
    """A config key from the environment, else from the repo `.env` (config only, never a secret)."""
    value = environ.get(key, "")
    if value:
        return value
    env_file = ROOT / ".env"
    if env_file.is_file():
        from dotenv import dotenv_values

        return str(dotenv_values(env_file).get(key) or "")
    return ""


def _secret_manager_fetcher(project: str) -> Fetcher:
    from google.cloud import secretmanager

    client = secretmanager.SecretManagerServiceClient()

    def fetch(secret: str) -> str:
        response = client.access_secret_version(name=f"projects/{project}/secrets/{secret}/versions/latest")
        return str(response.payload.data.decode("utf-8"))

    return fetch


def main(argv: list[str] | None = None) -> int:
    args_in = sys.argv[1:] if argv is None else argv
    command: list[str] = []
    if "--" in args_in:
        split = args_in.index("--")
        args_in, command = args_in[:split], args_in[split + 1 :]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="comma-separated ENV names: fetch just these")
    parser.add_argument("--strict", action="store_true", help="exit 1 when a secret cannot be read")
    parser.add_argument("--list", action="store_true", help="print the ENV -> secret mapping (names only) and exit")
    parser.add_argument("--check-env-file", metavar="PATH", help="exit 1 naming a mapped key the file sets to a value")
    args = parser.parse_args(args_in)

    try:
        mapping, sources = apply_local_overrides(
            *merge_local_secrets(
                parse_secret_mapping(CLOUDBUILD.read_text()),
                parse_local_secrets(_config_value("LOCAL_SECRETS", os.environ)),
            )
        )
    except SecretMappingError as exc:
        print(f"with_secrets: {exc}", file=sys.stderr)
        return 2

    if args.list:
        for env_name, secret in sorted(mapping.items()):
            print(f"{env_name} -> {secret}  [{sources[env_name]}]")
        return 0
    if args.check_env_file:
        leaked = secret_keys_in_env_file(Path(args.check_env_file).read_text(), mapping)
        if leaked:
            print(
                f"with_secrets: {args.check_env_file} sets secret keys {', '.join(leaked)}: secrets live only in "
                "Secret Manager (docs/07_deployment/README.md); empty these lines",
                file=sys.stderr,
            )
            return 1
        return 0
    if not command:
        parser.error("no command: usage is  with_secrets.py [--only K,..] [--strict] -- <command> [args...]")

    only = [k for k in args.only.split(",") if k] if args.only else None
    unknown = sorted(set(only or []) - set(mapping))
    if unknown:
        print(f"with_secrets: not in cloudbuild-dev.yaml or LOCAL_SECRETS: {', '.join(unknown)}", file=sys.stderr)
        return 2

    env = dict(os.environ)
    to_fetch = select_missing(mapping, env, only)
    if to_fetch:
        project = _config_value("GOOGLE_CLOUD_PROJECT", env)
        if not project:
            print("with_secrets: GOOGLE_CLOUD_PROJECT is not set (environment or .env)", file=sys.stderr)
            return 2
        try:
            fetch = _secret_manager_fetcher(project)
            values, failures = collect_secrets(to_fetch, fetch)
        except Exception as exc:  # noqa: BLE001 - client construction (ADC) failed: name the class only
            values, failures = {}, [f"all secrets ({type(exc).__name__} creating the client)"]
        for failure in failures:
            print(f"with_secrets: cannot read {failure}", file=sys.stderr)
        if failures and args.strict:
            return 1
        env.update(values)
    try:
        os.execvpe(command[0], command, env)
    except OSError as exc:
        print(f"with_secrets: cannot run {command[0]}: {type(exc).__name__}", file=sys.stderr)
        return 127


if __name__ == "__main__":
    sys.exit(main())
