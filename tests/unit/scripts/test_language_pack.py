"""The command that keeps the language packs in Firestore, whole: its arguments, the assembly
(`src/composition/language_pack_setup.py`), the bot's own parser and start checks, and the real store over the evaluating
fake. The pack is the invented one under a code the bot knows. Asserted: what ends up stored, and what a person is told
where he acts on it."""
import copy
from functools import lru_cache

import pytest

from scripts.coaching import language_pack
from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages, load_text_folder,
                                                             load_yaml_text)
from src.adapters.firestore_coaching_pack_store import FirestoreCoachingPackStore
from src.composition import coaching_setup, language_pack_setup
from src.composition.language_pack_start import load_language_packs
from src.config.environment import EnvironmentConfig
from src.domain.coaching.stored_pack import AddOutcome
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.pack_stored import PACK_LAYOUT, pack_of
from tests.support.firestore_eval import EvalDb
from tests.support.invented_pack import FILES, MANIFEST

PACKS = "development_language_packs"
SHIPPED = PROJECT_PACKAGES_ROOT / "types" / "learning" / "packs"
MAP, CHECKS, ERRORS, LOCK, A1 = "course_map.md", "checks.md", "l1/uk_ru.md", "ids.lock", "levels/a1.md"
PACKAGES, SKILLS = lru_cache(load_project_packages), lru_cache(coaching_setup.load_system_skills)


@pytest.fixture(autouse=True)
def db(monkeypatch):
    fake = EvalDb()
    fake.project = "toy-project"
    monkeypatch.setenv("FIRESTORE_DATABASE", "toy-database")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(language_pack, "async_client", lambda: fake)
    # Read from disk once for the file, not at every call: the packages and the skills are the shipped ones.
    monkeypatch.setattr(language_pack_setup, "load_project_packages", PACKAGES)
    monkeypatch.setattr(coaching_setup, "load_system_skills", SKILLS)
    return fake


@pytest.fixture
def folder(tmp_path):
    """`folder(version, (file, old, new), …)`: the invented pack's folder at that version, with those texts changed."""
    def write(version, *changes, code="es"):
        files = {**FILES, "pack.yaml": MANIFEST.replace("code: tt", f"code: {code}").replace("version: 3", f"version: {version}")}
        for name, old, new in changes:
            assert old in files.get(name, "") or not old, (name, old)
            files[name] = files.get(name, "").replace(old, new) if old else files.get(name, "") + new
        root = tmp_path / f"{code}-{version}-{len(list(tmp_path.iterdir()))}"
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return root
    return write


@pytest.fixture
def command(capsys):
    async def run(*argv):
        code = await language_pack.run([str(a) for a in argv])
        return code, capsys.readouterr().out
    return run


def _stored(db):
    return {name: copy.deepcopy(dict(col.docs)) for name, col in db.cols.items() if col.docs}


def _passport(db, code="es"):
    held = db.collection(PACKS).docs[code]
    return held["highest"], held["in_force"]


async def test_a_dry_run_says_what_it_would_do_and_writes_nothing_and_apply_does_it(db, folder, command):
    pack = folder(3)
    code, said = await command("upload", pack)
    assert code == 0 and _stored(db) == {}
    assert "es: version 3 is new, 28 records in 17 parts; none is in force" in said and "nothing written" in said
    code, said = await command("upload", pack, "--apply")
    assert code == 0 and "written: version 3 is in force" in said and _passport(db) == (3, {"1": 3})
    before = _stored(db)
    for again in (("upload", pack), ("upload", pack, "--apply")):           # run twice
        code, said = await command(*again)
        assert code == 0 and "version 3 is stored, equal, in force" in said and _stored(db) == before


@pytest.mark.slow
async def test_the_shipped_pack_goes_up_and_comes_back_as_the_folder_parses(db, command):
    code, said = await command("upload", SHIPPED / "es", "--apply")
    assert code == 0 and "es: version 6 is new, 1559 records in 39 parts" in said
    store = FirestoreCoachingPackStore(db, PACKS)
    shipped, = parse_packs(load_text_folder(SHIPPED), load_yaml_text)
    assert pack_of(await store.version("es", 6)) == shipped
    code, said = await command("upload", SHIPPED / "es")
    assert code == 0 and "version 6 is stored, equal, in force" in said


async def test_a_new_version_tells_what_it_adds_retires_and_links_anew(db, folder, command):
    await command("upload", folder(3), "--apply")
    later = folder(
        5, (MAP, "- F02 · toy phrases two", "- F03 · toy phrases three\n- F02 · toy phrases two"),
        ("levels/b2.md", "", "- F03 · toy phrases three\n"), (LOCK, "", "F03\n"),
        (ERRORS, "item: G01", "item: G03"), (ERRORS, "toy error three · item", "toy error three · retired: 2027-01-06 · item"),
        (ERRORS, "toy error two · l1: uk · item: G02 (nearest)", "toy error two · l1: uk · item: OR01 · appears: A2"),
        (A1, "uses: G01, F01", "uses: G01"))
    code, said = await command("upload", later, "--apply")
    assert code == 0 and "version 3 is in force" in said and _passport(db) == (5, {"1": 5})
    lines = [line.strip() for line in said.splitlines()]
    assert "ids added: 1 (F03)" in lines and "ids newly retired: 1 (XL003)" in lines and "links changed: 3" in lines
    assert "XL001 item: G01 -> G03" in lines and "XL002 item: G02 -> none" in lines and "CD001 uses: G01, F01 -> G01" in lines


@pytest.mark.parametrize("version, changes, why", [
    (3, [(MAP, "toy item one", "toy item 1")], "version 3 is stored with other content; raise `version` above 3"),
    (3, [("pack.yaml", "testish", "toyish")], "version 3 is stored with other content; raise `version` above 3"),
    (2, [], "version 2 is not stored; raise `version` above 3, the highest stored"),
    (4, [(CHECKS, "- CHK02 · a toy grammar gap · check: level · covers: none\n", ""), (LOCK, "CHK02\n", "")],
     "version 3 has ids this one lost: CHK02"),                             # the lock was edited too: only the store knows
    (4, [("pack.yaml", "testish", "zedish")], "zedish: already a name of the pack zz"),
    (4, [("open.md", "", "notes\n")], "packs/es/open.md: unknown file"),
    (4, [("pack.yaml", "code: es", "kode: es")], "names no code of a language"),
    (4, [("pack.yaml", "[uk, ru]", "[uk, pl]")], "learning:first_language takes"),     # a language no learner could name
])
async def test_what_an_upload_may_not_do_is_refused_by_name_and_nothing_is_written(db, folder, command, version, changes, why):
    await command("upload", folder(3), "--apply")
    db.collection(PACKS).docs["zz"] = {"code": "zz", "names": ["zedish"], "highest": 1, "in_force": {"1": 1}}
    before = _stored(db)
    code, said = await command("upload", folder(version, *changes), "--apply")
    assert code == 1 and "refused: " in said and why in said and _stored(db) == before


async def test_a_folder_that_is_not_there_and_a_code_that_is_no_languages_are_refused(db, folder, command, tmp_path):
    code, said = await command("upload", tmp_path / "none", "--apply")
    assert code == 1 and "no such folder" in said
    code, said = await command("upload", folder(1, code="other"), "--apply")       # the value of a course with no pack
    assert code == 1 and "named by its language code" in said and _stored(db) == {}


async def test_a_pack_that_would_not_come_back_as_it_was_is_refused(db, folder, command, monkeypatch):
    monkeypatch.setattr(language_pack_setup, "pack_of", lambda stored: None)
    code, said = await command("upload", folder(3), "--apply")
    assert code == 1 and "does not come back from its stored shape" in said and _stored(db) == {}


async def test_the_step_back_is_dry_first_and_an_upload_of_the_later_one_then_says_how_to_return(db, folder, command):
    await command("upload", folder(3), "--apply")
    await command("upload", folder(4), "--apply")
    code, said = await command("use", "es", 3)
    assert code == 0 and "version 3 in place of 4" in said and "nothing written" in said and _passport(db) == (4, {"1": 4})
    code, said = await command("use", "es", 3, "--apply")
    assert code == 0 and "written: version 3 is in force" in said and _passport(db) == (4, {"1": 3})
    code, said = await command("use", "es", 3, "--apply")
    assert code == 0 and "in force already" in said

    code, said = await command("upload", folder(4), "--apply")
    assert code == 1 and "NOT in force: version 3 is in force" in said and "use es 4 --apply" in said
    assert _passport(db) == (4, {"1": 3})


async def test_after_a_step_back_an_upload_is_held_to_the_highest_version_and_told_against_the_one_in_force(db, folder, command):
    with_f03 = [(LOCK, "", "F03\n"), ("levels/b2.md", "", "- F03 · toy three\n"), (MAP, "- F02 ·", "- F03 · toy three\n- F02 ·")]
    await command("upload", folder(3), "--apply")
    await command("upload", folder(4, *with_f03), "--apply")
    await command("use", "es", 3, "--apply")
    code, said = await command("upload", folder(5), "--apply")
    assert code == 1 and "version 4 has ids this one lost: F03" in said and _passport(db) == (4, {"1": 3})
    code, said = await command("upload", folder(5, *with_f03), "--apply")
    assert code == 0 and "ids added: 1 (F03)" in said and _passport(db) == (5, {"1": 5})


async def test_an_earlier_version_is_equal_though_the_pack_took_other_names_since(folder, command):
    await command("upload", folder(3), "--apply")
    await command("upload", folder(4, ("pack.yaml", "testish", "toyish")), "--apply")
    _, said = await command("upload", folder(3))
    assert "version 3 is stored, equal, NOT in force" in said


@pytest.mark.parametrize("argv, why", [
    (("use", "en", 1), "en: no such pack is stored"),
    (("use", "es", 9), "version 9 is not stored"),
])
async def test_only_a_stored_version_can_be_put_in_force(db, folder, command, argv, why):
    await command("upload", folder(3), "--apply")
    code, said = await command(*argv, "--apply")
    assert code == 1 and why in said and _passport(db) == (3, {"1": 3})


async def test_a_version_of_a_newer_shape_is_not_judged_nor_put_in_force_by_this_checkout(db, folder, command):
    await command("upload", folder(3), "--apply")
    await command("upload", folder(4), "--apply")
    db.collection(f"{PACKS}/es/versions").docs["4"]["layout"] = PACK_LAYOUT + 1
    for argv in (("use", "es", 4), ("upload", folder(4))):
        code, said = await command(*argv, "--apply")
        assert code == 1 and f"stored in layout {PACK_LAYOUT + 1}" in said


async def test_a_version_in_force_that_does_not_load_does_not_stop_the_one_that_mends_it(db, folder, command):
    await command("upload", folder(3), "--apply")
    db.collection(f"{PACKS}/es/versions/3/parts").docs["sounds"]["records"][0]["colour"] = "red"
    code, said = await command("upload", folder(4), "--apply")
    assert code == 0 and "not compared: es, version 3, sounds: a record holds 'colour'" in said
    assert _passport(db) == (4, {"1": 4})


async def test_every_run_names_the_place_it_is_about(folder, command):
    target = f"target: project toy-project, database toy-database, collection {PACKS}"
    for argv in (("upload", folder(3)), ("upload", folder(3), "--apply"), ("use", "es", 3)):
        _, said = await command(*argv)
        assert said.splitlines()[0] == target


async def test_one_letter_changed_in_the_store_is_not_equal(db, folder, command):
    await command("upload", folder(3), "--apply")
    part = db.collection(f"{PACKS}/es/versions/3/parts").docs["sounds"]
    part["records"][0]["text"] = part["records"][0]["text"].replace("toy", "tox")
    code, said = await command("upload", folder(3))
    assert code == 1 and "version 3 is stored with other content" in said


@pytest.mark.parametrize("breaks, why", [
    (lambda packs: packs.pop("es"), "es: versions are stored, their passport is missing"),
    (lambda packs: packs["es"].pop("in_force"), "es: its passport cannot be read: KeyError('in_force')"),
])
async def test_a_pack_whose_passport_is_missing_or_unreadable_is_refused_and_never_taken_for_a_new_one(
        db, folder, command, breaks, why):
    await command("upload", folder(3), "--apply")
    breaks(db.collection(PACKS).docs)
    before = _stored(db)
    for argv in (("upload", folder(3)), ("upload", folder(4), "--apply"), ("use", "es", 3, "--apply")):
        code, said = await command(*argv)
        assert code == 1 and f"refused: {why}" in said and _stored(db) == before


async def test_a_highest_version_that_lacks_a_part_is_named_and_no_upload_is_judged_against_it(db, folder, command):
    await command("upload", folder(3), "--apply")
    del db.collection(f"{PACKS}/es/versions/3/parts").docs["sounds"]
    for version in (3, 4):
        code, said = await command("upload", folder(version), "--apply")
        assert code == 1 and "version 3 is not whole, its part sounds is missing" in said and "raise `version`" not in said


@pytest.mark.parametrize("outcome, why", [
    (AddOutcome.ALREADY_THERE, "es: version 3 is stored, but the passport counts none above 0"),
    (AddOutcome.CONFLICT, "es: other uploads kept coming in between; run it again"),
])
async def test_judging_again_ends_after_a_few_rounds(db, folder, command, monkeypatch, outcome, why):
    async def never_added(self, pack, expected_highest):
        rounds.append(expected_highest)
        return outcome

    rounds = []
    monkeypatch.setattr(FirestoreCoachingPackStore, "add", never_added)
    code, said = await command("upload", folder(3), "--apply")
    assert code == 1 and f"refused: {why}" in said and len(rounds) == language_pack_setup.ROUNDS and _stored(db) == {}


async def test_an_error_of_the_store_is_never_told_as_nothing_written(folder, command, monkeypatch):
    async def fails(self, pack, expected_highest):
        raise ValueError("Failed to commit transaction in 5 attempts.")

    monkeypatch.setattr(FirestoreCoachingPackStore, "add", fails)
    with pytest.raises(ValueError, match="Failed to commit"):
        await command("upload", folder(3), "--apply")


async def test_an_upload_made_meanwhile_is_judged_again_before_anything_is_written(db, folder, command, monkeypatch):
    await command("upload", folder(3), "--apply")
    add, outcomes = FirestoreCoachingPackStore.add, []

    async def overtaken(self, pack, expected_highest):
        if not outcomes:        # another machine's upload of version 4, with an id this one lacks, between judging and writing
            outcomes.append("theirs")
            await command("upload", folder(4, (LOCK, "", "F03\n"), ("levels/b2.md", "", "- F03 · toy three\n"),
                                           (MAP, "- F02 ·", "- F03 · toy three\n- F02 ·")), "--apply")
        outcomes.append(await add(self, pack, expected_highest))
        return outcomes[-1]

    monkeypatch.setattr(FirestoreCoachingPackStore, "add", overtaken)
    code, said = await command("upload", folder(5), "--apply")
    assert outcomes == ["theirs", AddOutcome.ADDED, AddOutcome.CONFLICT]
    assert code == 1 and "version 4 has ids this one lost: F03" in said and _passport(db) == (4, {"1": 4})


async def test_a_language_the_bot_never_named_goes_up_and_the_start_says_the_line_the_command_printed(
        db, folder, command, caplog):
    printed = {}
    for code in ("es", "en"):
        names = ("pack.yaml", "[testish, Testisch]", f"[{code}ish]")
        for argv in (("upload", folder(3, names, code=code), "--apply"), ("upload", folder(3, names, code=code))):
            exit_code, said = await command(*argv)          # new, then stored and equal: the same line
            line, = (told for told in said.splitlines() if "digest" in told)
            assert exit_code == 0 and printed.setdefault(code, line) == line
    with caplog.at_level("INFO"):
        await load_language_packs(db, EnvironmentConfig())
    said_at_start = [r.getMessage() for r in caplog.records if "digest" in r.getMessage()]
    assert sorted(said_at_start) == sorted(f"[Packs] {line}" for line in printed.values())
