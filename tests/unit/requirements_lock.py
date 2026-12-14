"""Reads the hash-locked requirement files `make lock` writes (`requirements*.txt`, generated from `requirements*.in`).

A lock holds one exact pin per installed distribution, each at column 0 and followed by indented `--hash` and `# via`
lines. `locked()` returns those pins and fails on a requirement line that is not an exact pin."""
import re
from pathlib import Path
from typing import Dict

ROOT = Path(__file__).resolve().parents[2]
_PIN = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==([^\s;\\]+)")


def canonical(name: str) -> str:
    """The PEP 503 name of a requirement name: extras dropped, lower case, each run of `-`, `_`, `.` one dash."""
    return re.sub(r"[-_.]+", "-", name.split("[", 1)[0].strip()).lower()


def locked(path: str) -> Dict[str, str]:
    """{canonical name: version} of every distribution a lock file installs."""
    out: Dict[str, str] = {}
    for line in (ROOT / path).read_text().splitlines():
        if not line.strip() or line[0].isspace() or line.startswith(("#", "-")):
            continue
        match = _PIN.fullmatch(line.rstrip(" \\"))
        assert match, f"{path}: not an exact pin: {line!r}"
        out[canonical(match.group(1))] = match.group(2)
    assert out, f"{path} locks nothing"
    return out
