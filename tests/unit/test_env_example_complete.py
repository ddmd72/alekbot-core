"""`.env.example` is the owner's restore guide for `.env`: it must name every key the repo takes from `.env`.

Two sources are checked, both read from the repository text (the real `.env` is never touched):
the Makefile (every `$(NAME)` it uses that it does not define itself, minus the command-line
parameters listed below) and `load_settings()` (every key of its settings dict). The file must also
hold no key twice, so a later edit cannot silently shadow an earlier line.
"""

import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Makefile names that are not `.env` keys: make built-ins and per-run command-line parameters
# (`make deploy DRIVE_FIRST_PASS=1`, `make fetch-logs K=100`, ...).
_MAKE_NOT_ENV = {
    "MAKE", "CURDIR", "MAKEFLAGS", "SHELL",
    "DRIVE_FIRST_PASS", "DRY_RUN", "EXECUTION", "MAX_USD", "ONLY", "PROVIDER", "REF", "SHARD", "SHARDS",
    "DURATIONS", "SKIP_REPORT_PATH", "ENV_FILE",
    "PROJECT", "FORCE",  # `make env-restore PROJECT=<id> FORCE=1`
    "ALLOW_DIRTY_DEPLOY",  # `make deploy ALLOW_DIRTY_DEPLOY=1`, one-off; in `.env` it would disable the guard for every deploy
}


def _example_keys() -> list[str]:
    """Every key set in `.env.example`, active or commented out (`# KEY=value`), in file order."""
    keys = []
    for line in (ROOT / ".env.example").read_text().splitlines():
        match = re.match(r"^#?\s*([A-Z][A-Z0-9_]*)=", line)
        if match:
            keys.append(match.group(1))
    return keys


def _makefile_env_keys() -> set[str]:
    text = (ROOT / "Makefile").read_text()
    used = set(re.findall(r"\$\(([A-Z][A-Z0-9_]*)\)", text)) | set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)\}", text))
    defined = set(re.findall(r"^(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*[:?+]?=", text, re.M))
    return used - defined - _MAKE_NOT_ENV


def _load_settings_keys() -> set[str]:
    tree = ast.parse((ROOT / "src/config/settings.py").read_text())
    func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "load_settings")
    for node in ast.walk(func):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "settings" for t in node.targets) \
                and isinstance(node.value, ast.Dict):
            keys = {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
            return keys - {"ENVIRONMENT_CONFIG"}
    raise AssertionError("load_settings() no longer builds a `settings = {...}` dict")


def test_env_example_has_no_duplicate_key():
    duplicates = sorted(k for k, n in Counter(_example_keys()).items() if n > 1)
    assert not duplicates, f".env.example lists these keys twice: {duplicates}"


def test_env_example_names_every_makefile_key():
    missing = sorted(_makefile_env_keys() - set(_example_keys()))
    assert not missing, f"the Makefile takes these keys from .env but .env.example does not name them: {missing}"


def test_env_example_names_every_load_settings_key():
    missing = sorted(_load_settings_keys() - set(_example_keys()))
    assert not missing, f"load_settings() lists these keys but .env.example does not name them: {missing}"
