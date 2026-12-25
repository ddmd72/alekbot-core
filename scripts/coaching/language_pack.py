"""Keep the language packs of the Learning type in Firestore (decisions/coaching_packs_in_firestore.md).

    python -m scripts.coaching.language_pack upload <folder>            # dry run: what it would do
    python -m scripts.coaching.language_pack upload <folder> --apply    # store the version and put it in force
    python -m scripts.coaching.language_pack use <code> <version> [--apply]    # put a stored version in force

`<folder>` holds one pack: `pack.yaml` and the files it names, nothing else. Without `--apply` nothing is written. The dry
run of a version already stored says whether it is equal and in force. Exit code 0 when the version asked for is in
force, or would be with `--apply`; 1 otherwise. What is checked and why: `src/composition/language_pack_setup.py`.
"""
import argparse
import asyncio
import sys
from pathlib import Path
from typing import List, Optional

from scripts._firestore import async_client
from src.composition.language_pack_setup import target, upload, use
from src.composition.language_pack_start import build_language_pack_store
from src.config.environment import EnvironmentConfig


def _arguments(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    up = commands.add_parser("upload", help="store a pack's folder as a new version")
    up.add_argument("folder", type=Path)
    back = commands.add_parser("use", help="put a stored version in force")
    back.add_argument("code")
    back.add_argument("version", type=int)
    for command in (up, back):
        command.add_argument("--apply", action="store_true", help="write; without it the command only prints")
    return parser.parse_args(argv)


async def run(argv: Optional[List[str]] = None) -> int:
    args = _arguments(argv)
    db, env_config = async_client(), EnvironmentConfig()
    print(target(db, env_config), flush=True)       # known at run time only: no tracked file names it
    store = build_language_pack_store(db, env_config)
    if args.command == "upload":
        answer = await upload(store, args.folder, apply=args.apply)
    else:
        answer = await use(store, args.code, args.version, apply=args.apply)
    print("\n".join(answer.lines))
    return 0 if answer.ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
