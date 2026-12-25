"""The packs the bot runs on, from the store to the type and to a course (`src/composition/language_pack_start.py`,
decisions/coaching_packs_in_firestore.md): through the real adapter over the suite's Firestore fake.

First that a course cannot tell where its pack came from: the descriptor over the store equals the one over the folder,
and so does the copy a course writes. Then what each bad pack does to the bot. The packs are the shipped Spanish one and
the invented one under codes of its own."""
import copy
from dataclasses import replace

import pytest

import main
from src.adapters.filesystem_project_template_loader import (PROJECT_PACKAGES_ROOT, load_project_packages,
                                                             load_yaml_text)
from src.adapters.firestore_coaching_pack_store import FirestoreCoachingPackStore
from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.composition import coaching_setup
from src.composition.coaching_setup import _type_data, build_coaching_kernel
from src.composition.language_pack_start import load_language_packs
from src.composition.project_setup import build_project_basis
from src.config.environment import EnvironmentConfig
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.stored_pack import told
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.pack_stored import PACK_LAYOUT, stored_of
from src.domain.project_template import TemplateError
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.write_service import CoachingWriteService
from tests.support.coaching_store_kit import CLIENT_DAYS, PROJECTS, CoachingStoreKit
from tests.support.firestore_eval import EvalDb
from tests.support.invented_pack import pack_files, under
from tests.support.stored_packs import COLLECTION, seed_packs, shipped_pack
from tests.unit.coaching.write_world import Clock, World, item

PACKAGES = load_project_packages(PROJECT_PACKAGES_ROOT)
FOLDER = _type_data(PACKAGES, "learning")
CONFIG = EnvironmentConfig()


def _invented(code="es", version=3):
    pack, = parse_packs(under(pack_files()), load_yaml_text)
    return stored_of(replace(pack, code=code, version=version, names=(f"{code}ish",)))


@pytest.fixture(autouse=True)
def development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")


@pytest.fixture
def db():
    return EvalDb()


def _part(db, name, code="es", version=3):
    return db.collection(f"{COLLECTION}/{code}/versions/{version}/parts").docs[name]


async def _taken(db):
    return {pack.code: pack.version for pack in (await load_language_packs(db, CONFIG))["learning"]}


async def _type_of(db):
    return descriptor(_type_data(PACKAGES, "learning", await load_language_packs(db, CONFIG)))


def _languages(made):
    value, = (spec for spec in made.vocabulary.attribute("learning:language").fields if spec.name == "value")
    return value.values


# ------------------------------------------------------------------------------- a course cannot tell

def _change_a_letter(db):
    record = _part(db, "sounds", version=shipped_pack().version)["records"][0]
    assert "a" in record["text"]
    record["text"] = record["text"].replace("a", "o", 1)


@pytest.mark.slow
async def test_the_type_over_the_store_is_the_type_over_the_folder_to_the_letter(db):
    seed_packs(db)
    of_the_folder = descriptor(FOLDER)
    assert await _type_of(db) == of_the_folder
    _change_a_letter(db)
    assert await _type_of(db) != of_the_folder


async def _a_course_copies(registry, code="es"):
    """The pack's copy as stored once a new course has named its language: (the records, the parts' documents), through the
    real write service and store."""
    kit = CoachingStoreKit(EvalDb)
    kit.store = FirestoreCoachingStore(kit.db, PROJECTS, CLIENT_DAYS, StoreSchema.of(registry.descriptors()), meter=kit.meter)
    writes = CoachingWriteService(kit.store, registry, AfterWriteDispatch({}).dispatch, clock=Clock())
    answer = await writes.write(replace(World.run(None), package="learning"), {"step": "start", "records": [
        item("set", attribute="learning:language", fields={"value": code})]})
    assert not answer.failed, answer.text
    stored = {path: copy.deepcopy(dict(held.docs)) for path, held in kit.db.cols.items()
              if held.docs and "coaching_code_pack_copies" in path}
    records, = (docs for path, docs in stored.items() if path.endswith("coaching_code_pack_copies"))
    parts, = (docs for path, docs in stored.items() if not path.endswith("coaching_code_pack_copies"))
    for record in records.values():
        record.pop("ts", None)
    return records, parts


@pytest.mark.slow
async def test_a_course_copies_the_same_record_and_parts_from_the_store_as_from_the_folder(db):
    seed_packs(db)
    of_the_folder = await _a_course_copies(build_coaching_kernel(PACKAGES))
    of_the_store = await _a_course_copies(build_coaching_kernel(PACKAGES, packs=await load_language_packs(db, CONFIG)))
    records, parts = of_the_folder
    assert list(records) == ["pc-1"] and len(parts) == 39
    assert of_the_store == of_the_folder
    _change_a_letter(db)
    changed = await _a_course_copies(build_coaching_kernel(PACKAGES, packs=await load_language_packs(db, CONFIG)))
    assert changed[0] == records and [name for name in parts if changed[1][name] != parts[name]] == ["sounds"]


async def test_with_spanish_alone_a_course_may_name_exactly_the_languages_of_today(db):
    seed_packs(db)
    assert _languages(await _type_of(db)) == _languages(descriptor(FOLDER)) == ("es", "other")


async def test_a_language_the_code_does_not_name_is_there_once_its_pack_is_stored(db):
    seed_packs(db, _invented("es"), _invented("en"), _invented("de"))
    registry = build_coaching_kernel(PACKAGES, packs=await load_language_packs(db, CONFIG))
    assert _languages(registry.entry("learning").descriptor) == ("es", "de", "en", "other")
    records, _ = await _a_course_copies(registry, "en")
    assert records["pc-1"]["pack"] == "en"


# ------------------------------------------------------------------------------- a bad pack

def _unknown_field(db, code="es", version=3):
    _part(db, "sounds", code, version)["records"][0]["colour"] = "red"


def _missing_part(db, code="es", version=3):
    del db.collection(f"{COLLECTION}/{code}/versions/{version}/parts").docs["sounds"]


def _no_list_of_parts(db, code="es", version=3):
    del db.collection(f"{COLLECTION}/{code}/versions").docs[str(version)]["parts"]


def _unknown_first_language(db, code="es", version=3):
    db.collection(f"{COLLECTION}/{code}/versions").docs[str(version)]["about"] = {
        "layers": [{"name": "uk_ru", "languages": ["uk", "pl"], "file": "l1/uk_ru.md"}]}


BAD = [(_unknown_field, "a record holds 'colour'"), (_missing_part, "its part sounds is missing"),
       (_no_list_of_parts, "KeyError('parts')"), (_unknown_first_language, "learning:first_language takes")]


def _errors(caplog):
    return [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]


@pytest.mark.parametrize("breaks, why", BAD)
async def test_a_bad_english_leaves_the_spanish_and_the_bot_as_they_are(db, caplog, breaks, why):
    seed_packs(db, _invented("es"), _invented("en"))
    breaks(db, code="en")
    with caplog.at_level("INFO"):
        made = await _type_of(db)
    assert _languages(made) == ("es", "other") and made.pack.copy("es").version == 3
    refused, left_out = _errors(caplog)
    assert "[Packs] en: version 3 is not used" in refused and why in refused and "[Packs] en: left out" in left_out


@pytest.mark.parametrize("breaks, why", BAD)
async def test_a_bad_version_in_force_gives_way_to_the_newest_earlier_one_that_loads(db, caplog, breaks, why):
    seed_packs(db, *(_invented(version=number) for number in (3, 4, 6, 7)))
    for number in (6, 7):
        breaks(db, version=number)
    with caplog.at_level("INFO"):
        assert await _taken(db) == {"es": 4}
    errors = _errors(caplog)
    assert [e.split(" is not used")[0] for e in errors] == ["[Packs] es: version 7", "[Packs] es: version 6"]
    assert all(why in e for e in errors) and f"{told(_invented(version=4))}, in place of version 7" in caplog.text


async def test_after_a_step_back_a_bad_version_never_gives_way_to_the_later_one_withdrawn(db):
    seed_packs(db, _invented(version=3), _invented(version=4), _invented(version=5))
    await FirestoreCoachingPackStore(db, COLLECTION).put_in_force("es", 4)
    assert await _taken(db) == {"es": 4}
    _unknown_field(db, version=4)
    assert await _taken(db) == {"es": 3}


async def test_a_pack_only_in_a_layout_above_ours_is_skipped_with_one_line_and_the_older_layout_goes_on(db, caplog):
    seed_packs(db, _invented("es"), replace(_invented("es", 8), layout=PACK_LAYOUT + 1),
               replace(_invented("en"), layout=PACK_LAYOUT + 1))
    with caplog.at_level("INFO"):
        assert await _taken(db) == {"es": 3}
    of_english, = (r for r in caplog.records if "[Packs] en" in r.getMessage())
    assert of_english.levelname == "WARNING" and "skipped" in of_english.getMessage() and _errors(caplog) == []


@pytest.mark.parametrize("held", [(), ("en",)], ids=("empty", "english alone"))
async def test_a_start_without_the_declared_language_is_refused_and_names_it(db, held):
    if held:
        seed_packs(db, *(_invented(code) for code in held))
    packs = await load_language_packs(db, CONFIG)
    with pytest.raises(TemplateError, match="coaching types refused: learning: .*no pack for es"):
        build_project_basis(db, CONFIG, packs)


async def test_a_store_that_does_not_answer_is_no_bad_pack_and_no_older_version_is_taken(db, monkeypatch):
    async def fails(self, code, number):
        raise ConnectionError("the store does not answer")

    seed_packs(db, _invented(version=3), _invented(version=4))
    monkeypatch.setattr(FirestoreCoachingPackStore, "version", fails)
    with pytest.raises(ConnectionError):
        await load_language_packs(db, CONFIG)


async def test_with_learning_not_registered_nothing_is_read(monkeypatch):
    monkeypatch.setattr(coaching_setup, "COACHING_TYPES", ())
    assert await load_language_packs(None, CONFIG) == {}


# ------------------------------------------------------------------------------- the start itself

async def test_each_pack_gives_one_line_with_its_version_parts_and_digest(db, caplog):
    seed_packs(db)
    with caplog.at_level("INFO"):
        await load_language_packs(db, CONFIG)
    line, = (r.getMessage() for r in caplog.records if "[Packs]" in r.getMessage())
    assert line == f"[Packs] {told(shipped_pack())}" and line.startswith("[Packs] es: version 6, 39 parts, digest ")


async def test_the_basis_built_from_the_store_parses_no_folder(db, monkeypatch):
    def parse(*args):
        raise AssertionError("the folder's packs are not parsed")

    seed_packs(db)
    packs = await load_language_packs(db, CONFIG)
    monkeypatch.setattr(coaching_setup, "parse_packs", parse)
    monkeypatch.setattr("src.domain.coaching_types.learning.descriptor.parse_packs", parse)
    made = build_project_basis(db, CONFIG, packs).coaching_registry.entry("learning").descriptor
    assert made.pack.copy("es").version == 6


async def test_the_main_service_hands_the_stored_packs_to_its_graph(db, monkeypatch):
    class Built(Exception):
        pass

    given = []

    def graph(config, db_client, packs):
        given.append((db_client, packs))
        raise Built

    async def opened(config):
        return db

    seed_packs(db, _invented("es"))
    for name in ("init_telemetry", "build_memory_telemetry"):
        monkeypatch.setattr(main, name, lambda *args: None)
    monkeypatch.setattr(main, "load_settings", lambda: {"ENVIRONMENT_CONFIG": CONFIG})
    monkeypatch.setattr(main, "open_firestore", opened)
    monkeypatch.setattr(main, "build_application_graph", graph)
    with pytest.raises((Built, SystemExit)):
        await main.main()
    assert given == [(db, {"learning": (_invented("es"),)})]


async def test_a_pack_only_the_kernels_validation_refuses_does_not_stop_the_start_either(db, caplog):
    """A layer's name becomes the name of pages: what is wrong with it shows in no record, only in the finished type."""
    seed_packs(db, _invented("es"), _invented("en"))
    db.collection(f"{COLLECTION}/en/versions").docs["3"]["about"] = {
        "layers": [{"name": "x/y", "languages": ["uk", "ru"], "file": "l1/uk_ru.md"}]}
    packs = await load_language_packs(db, CONFIG)
    made = build_project_basis(db, CONFIG, packs).coaching_registry.entry("learning").descriptor
    assert _languages(made) == ("es", "other") and made.pack.copy("es").version == 3
    refused, left_out = _errors(caplog)
    assert "[Packs] en: version 3 is not used" in refused and "x/y" in refused and "[Packs] en: left out" in left_out
