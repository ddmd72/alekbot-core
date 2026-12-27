"""A Learning course's pages (`domain/coaching_types/learning/pages.py`) as the tutor opens them: through the kernel's
page service, over the course's own copy of the invented pack, its values and its words file. Every value is invented."""
import re
from dataclasses import replace
from datetime import date, timedelta

import pytest

from src.adapters.filesystem_project_template_loader import load_yaml_text
from src.adapters.firestore_coaching_store import FirestoreCoachingStore
from src.adapters.firestore_project_store import FirestoreProjectStore
from src.composition.coaching_setup import ServicesDeps, _type_data, learning_services
from src.domain.coaching.api import PageExtra
from src.domain.coaching.records import ProgrammeRoot
from src.domain.coaching.registry import CoachingRegistry, TypeRegistration
from src.domain.coaching.store_schema import StoreSchema
from src.domain.coaching.summary import RunKind, render_summary
from src.domain.coaching.validation import TypeAssets
from src.domain.coaching_types.learning.course_pack import parse_packs
from src.domain.coaching_types.learning.descriptor import descriptor
from src.domain.coaching_types.learning.pack import parts_of
from src.domain.project import Project, ProjectExecutionSetting
from src.domain.user import PerformanceTier
from src.domain.workspace import VIEW_MAX_BYTES, VIEW_MAX_LINE_CHARS
from src.services.coaching.after_write import AfterWriteDispatch
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.coaching.write_service import CoachingWriteService
from src.services.project_registry_guard import ProjectRegistryGuard
from tests.support.coaching_store_kit import (
    CLIENT_DAYS,
    PROJECTS,
    SLUG,
    USER,
    CoachingStoreKit,
    at,
    sitting,
    value,
)
from tests.support.invented_pack import ladder_files, replaced, under
from tests.support.learning_kit import DAY, PACKAGES, facts, word, words_file
from tests.unit.coaching.write_world import Clock, World, item
from tests.unit.services.workspace_fakes import InMemoryWorkspaceStore

SHIPPED = _type_data(PACKAGES, "learning")
ORDER = {"es/levels/b1plus.md": "## 9. Order inside the half-level\n1. Toy step: F02 → CD006. Reason: a toy reason\n"}


def _pack_files():
    files = under(replaced("pack.yaml", "code: tt", "code: es"), "es")
    return {**files, **{name: files[name] + text for name, text in ORDER.items()}}


LEARNING = descriptor(replace(SHIPPED, packs=_pack_files()))
TEXTS = frozenset(use.skill for use in LEARNING.steps.uses) | {t for box in LEARNING.boxes for t in box.texts}


class Course(CoachingStoreKit):
    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        self.store = FirestoreCoachingStore(self.db, PROJECTS, CLIENT_DAYS, StoreSchema.of([LEARNING]), meter=self.meter)
        self.projects, self.files = FirestoreProjectStore(self.db, PROJECTS), InMemoryWorkspaceStore()
        services = learning_services(ServicesDeps(self.projects, self.files, ProjectRegistryGuard(self.projects, PACKAGES)))
        texts = frozenset(use.skill for use in LEARNING.steps.uses) | {t for box in LEARNING.boxes for t in box.texts}
        registry = CoachingRegistry.build([TypeRegistration(LEARNING, TypeAssets(texts, texts))])
        self.pages = ClientPagesService(ProgrammeReader(self.store, registry, {"learning": services}), self.store,
                                        clock=lambda: at(DAY, 600))
        self.writes = CoachingWriteService(self.store, registry, AfterWriteDispatch({}).dispatch, clock=Clock())

    async def open(self, language="es") -> None:
        await self.projects.create_project(Project(
            user_id=USER, slug=SLUG, template="learning", created_at=at(DAY), provenance_key="toy-key-one",
            execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED)))
        await self.store.create_root(USER, SLUG, ProgrammeRoot(package="learning", form_version=1, created_at=at(DAY),
                                                              start_on=DAY))
        fields = {"value": language, **({"name": "toy tongue"} if language == "other" else {})}
        answer = await self.writes.write(replace(World.run(None), package="learning"), {"step": "start", "records": [
            item("set", attribute="learning:language", fields=fields)]})
        assert not answer.failed, answer.text

    async def lines(self, page):
        text = await self.pages.read(USER, SLUG, page)
        assert text.startswith(f"[client/{page} · read-only") and text.endswith("\n")
        return text.split("\n")[1:-1]


@pytest.fixture
async def course(kit_db):
    c = Course(kit_db)
    await c.open()
    return c


async def test_the_levels_page_says_each_skills_level_and_which_have_none(course):
    level = replace(value("val-901", "learning:level", {"value": "A2"}, DAY, key="speaking", by="intake"),
                    standing="provisional")
    await course.append(level, value("val-902", "learning:stage", {"value": "learning-words"}, DAY, 1, by="intake"))
    assert await course.lines("levels.md") == [
        "val-901 value learning:level:speaking · value A2 · standing provisional · by intake on 2027-03-08",
        "val-902 value learning:stage · value learning-words · by intake on 2027-03-08",
        "(no level yet: listening, reading, writing)"]
    assert "learning:level" in await course.pages.history(USER, SLUG, "levels.md", "A2")


async def test_the_words_page_holds_each_phrase_in_one_list(course):
    course.files.seed(USER, f"projects/{SLUG}/words.md", words_file(
        word("W1", step=3), word("W2", step=1), word("W3", step=2, parked_until=date(2027, 4, 2)),
        word("W4", step=1, dropped=date(2027, 3, 1)), word("W5").replace("2027-03-08", "soon"),
        word("W6", step=4, corrected=date(2027, 3, 2))))
    lines = await course.lines("words.md")
    heads = [line.split(" · ")[0] if line.startswith("W") else line for line in lines if line]
    assert [re.sub(r"(W\d) word .*", r"\1", head) for head in heads] == [
        "## learnt: 2", "W1", "W6", "## under review: 2", "W2", "W3", "## dropped: 1", "W4",
        "(in no list, their schedule does not read: W5)"]
    by_id = {line.split(" ")[0]: line for line in lines if line.startswith("W")}
    assert "parked until 2027-04-02" in by_id["W3"] and "dropped 2027-03-01" in by_id["W4"]
    assert by_id["W6"].endswith("corrected 2027-03-02, not said in a call since") and "corrected" not in by_id["W1"]


async def test_a_corrected_phrase_said_in_a_call_since_carries_no_note_of_the_correction(course):
    course.files.seed(USER, f"projects/{SLUG}/words.md", words_file(
        word("W1", step=4, corrected=date(2027, 3, 2), said_in_call=date(2027, 3, 3)),
        word("W2", step=4, corrected=date(2027, 3, 2), said_in_call=date(2027, 3, 2))))
    by_id = {line.split(" ")[0]: line for line in await course.lines("words.md") if line.startswith("W")}
    assert "corrected" not in by_id["W1"] and by_id["W2"].endswith("corrected 2027-03-02, not said in a call since")


async def test_the_can_dos_page_says_what_the_learner_does_with_each(course):
    await course.append(value("val-901", "learning:can_do", {"value": "with_help"}, DAY, key="CD001"),
                        value("val-902", "learning:can_do", {"excused": True}, DAY, 1, key="CD003"),
                        value("val-903", "learning:can_do", {"value": "alone"}, DAY, 2, key="CD099"))
    assert await course.lines("can-dos.md") == [
        "CD001 can_do A1 · listening · do toy thing one · with_help, checked 2027-03-08",
        "CD002 can_do A1 · reading · do toy thing two",
        "CD003 can_do A1+ · speaking · do toy thing three · not judged, checked 2027-03-08, excused",
        "CD004 can_do A2 · writing · do toy thing four",
        "CD005 can_do B1 · listening · do toy thing five · retired",
        "CD006 can_do B1+ · listening · do toy thing six",
        "CD099 can_do alone, checked 2027-03-08"]


async def test_an_items_page_has_its_whole_record_and_its_label_in_each_skill(course):
    await course.append(
        value("val-901", "learning:item_label", {"value": "shaky", "next_check": date(2027, 3, 20), "check": "say it"}, DAY,
              key="G01:writing"),
        value("val-902", "learning:item_label", {"value": "known_use"}, DAY, 1, key="G01:speaking"),
        value("val-903", "learning:item_label", {"value": "unknown"}, DAY, 2, key="G02:writing"))
    line, = await course.lines("programme-items/grammar-a1.md")
    assert line.startswith("G01 grammar A1 · toy item one · correct_from: A1 · check: say toy one · fields: ")
    assert "speaking: known_use, checked 2027-03-08" in line and "G02" not in line
    assert "writing: shaky, checked 2027-03-08, next check 2027-03-20, how: say it" in line
    assert await course.lines("programme-items/order-b1plus.md") == [
        "ST601 order B1+ · Toy step: F02 → CD006. · items: F02 · can_dos: CD006 · reason: a toy reason"]
    await course.append(value("val-904", "learning:item_label", {"value": "shaky"}, DAY, 3, key="S01:listening"))
    sound = next(line for line in await course.lines("programme-items/sounds.md") if line.startswith("S01 "))
    assert sound.endswith('listening: shaky, checked 2027-03-08, why: "said so"')
    cando = (await course.lines("programme-items/cando-a1.md"))[0]
    assert "prompts: p1 a toy till; p2 a toy note" in cando


def _because(record, why):
    return replace(record, envelope=replace(record.envelope, why=why))


async def test_a_shaky_label_says_why_in_short(course):
    said = "The toy ending came right twice, the toy stem " + "slipped again " * 20
    await course.append(
        _because(value("val-901", "learning:item_label", {"value": "shaky"}, DAY, key="G01:writing"), said),
        _because(value("val-902", "learning:item_label", {"value": "known_use"}, DAY, 1, key="G01:speaking"), "Always right."))
    lines = await course.lines("programme-items/grammar-a1.md")
    line = next(line for line in lines if line.startswith("G01 "))
    shown = re.search(r'writing: shaky, checked 2027-03-08, why: "([^"]*)"', line).group(1)
    assert said.startswith(shown) and shown.endswith(("slipped", "again")) and 100 < len(shown) <= 160
    assert "Always right" not in line and all(len(each) <= VIEW_MAX_LINE_CHARS for each in lines)


async def test_the_parts_are_listed_in_their_folder_and_a_search_of_the_root_opens_none(course):
    top = await course.pages.listing(USER, SLUG, "")
    assert "programme-items/" in top and "words.md" in top and not any(n.startswith("programme-items/g") for n in top)
    held = await course.pages.listing(USER, SLUG, "programme-items/")
    assert {name[len("programme-items/"):-3] for name in held} >= set(
        parts_of(parse_packs(_pack_files(), load_yaml_text)[0])) and len(set(held)) == len(held)


async def test_a_course_no_pack_covers_is_told_so_and_not_shown_the_loaded_pack(kit_db):
    course = Course(kit_db)
    await course.open(language="other")
    for page in ("can-dos.md", "programme-items/grammar-a1.md"):
        assert await course.lines(page) == ["(the course has no copy of a pack, or its copy holds no such part)"]
    assert await course.lines("words.md") == ["", "## learnt: 0", "", "## under review: 0", "", "## dropped: 0"]


async def test_a_page_reads_its_own_records_and_no_others(course):
    await course.append(value("val-901", "learning:can_do", {"value": "alone"}, DAY, key="CD001"),
                        value("val-902", "learning:item_label", {"value": "shaky"}, DAY, 1, key="G01:writing"))
    cost = {}
    for page in ("levels.md", "words.md", "can-dos.md", "programme-items/grammar-a1.md", "programme-items/checks.md"):
        course.meter.take()
        await course.lines(page)
        cost[page] = course.meter.take()
    assert cost["levels.md"] == cost["words.md"]                    # the facts alone: words.md is a file
    assert cost["can-dos.md"] == cost["levels.md"] + 1 + 1 + 5      # the value, the copy, its five parts
    assert cost["programme-items/checks.md"] == cost["levels.md"] + 2       # the copy and its part: it shows no label
    assert cost["programme-items/grammar-a1.md"] == cost["programme-items/checks.md"] + 1 + 1     # the label, the answers since


async def test_a_search_of_the_parts_reads_what_they_share_once(course):
    """The root, the facts, the copy, the labels and the answers since are read once for the whole call; each page adds its own
    part."""
    await course.append(*(value(f"val-90{n}", "learning:item_label", {"value": "shaky"}, DAY, n, key=f"{item}:writing")
                          for n, item in enumerate(("G01", "G02", "F01"))))
    names = await course.pages.listing(USER, SLUG, "programme-items/")
    course.meter.take()
    alone = {name: "\n".join(await course.lines(name)) for name in names}
    one_by_one = course.meter.take()
    await course.lines("levels.md")
    facts_alone = course.meter.take()
    held = {f"programme-items/{part}.md" for part in course.raw("coaching_code_pack_copies")["pc-1"]["parts"]}
    assert held < set(names)                        # the pack teaches less than its pages name: no read for the others
    found = dict(await course.pages.texts(USER, SLUG, "programme-items/"))
    assert course.meter.take() == facts_alone + 1 + 3 + 1 + len(held)     # the copy, the labels, the answers since, a part each
    assert one_by_one > len(names) * facts_alone
    assert {name: "\n".join(text.split("\n")[1:-1]) for name, text in found.items()} == alone


async def test_a_page_opened_after_a_search_shows_what_was_written_since(course):
    await course.pages.texts(USER, SLUG, "programme-items/")
    await course.append(value("val-901", "learning:item_label", {"value": "shaky"}, DAY, key="G01:writing"))
    (_, text), = await course.pages.texts(USER, SLUG, "programme-items/grammar-a1.md")
    assert "writing: shaky" in text


async def test_the_chats_summary_after_weeks_away_names_the_last_lesson_at_no_read_more(course):
    """The day comes from the anchor a closed lesson leaves, in the projection every run's start reads."""
    async def start(day):
        course.meter.take()
        found = await course.pages._reader.read(USER, SLUG, "learning", day, DAY)
        return render_summary(found, RunKind.CHAT).text, course.meter.take()

    never, before = await start(DAY + timedelta(days=21))
    held = sitting(1, DAY, box="learning:lesson")
    await CoachingStoreKit.open(course, held)
    await course.close(held)
    later, after = await start(DAY + timedelta(days=21))
    assert "last sittings" not in never and "the latest one was on 2027-03-08, and client/sittings/2027-03.md" in later
    assert after == before


def test_every_page_of_the_shipped_pack_can_be_viewed_whole():
    """A view is cut at `VIEW_MAX_BYTES` and a line at `VIEW_MAX_LINE_CHARS`; every line of a record starts with its
    id, so a search finds the record it belongs to."""
    parts = parts_of(next(p for p in parse_packs(SHIPPED.packs, load_yaml_text) if p.code == "es"))
    labels = tuple(value(f"val-{n}", "learning:item_label", {"value": "known_paper"}, DAY, key=f"{r['id']}:{skill}")
                   for n, r in enumerate(parts["phrases"]) for skill in ("speaking", "writing"))
    shipped = descriptor(SHIPPED).views.pages
    assert {p.name for p in shipped} >= {f"programme-items/{part}.md" for part in parts}
    for page in shipped:
        held = {r.name: parts[r.name] for r in page.reads if r.name in parts}
        text = page.render(facts(), PageExtra(parts=held, values={"learning:item_label": labels}))
        assert len(text.encode("utf-8")) <= VIEW_MAX_BYTES, page.name
        ids = {r["id"] for records in held.values() for r in records}
        for line in text.split("\n")[1:]:
            assert len(line) <= VIEW_MAX_LINE_CHARS and (not held or not line or line.split(" ")[0] in ids), line


MISTAKES = "typical-mistakes.md"


async def _mistakes(course, *told):
    """The ids the page lists, after the learner's `told` ((attribute, key, value), ...), and its text."""
    for n, (attribute, key, said) in enumerate(told):
        await course.append(value(f"val-91{n}", attribute, {"value": said}, DAY, n, key=key))
    text = await course.pages.read(USER, SLUG, MISTAKES)
    return re.findall(r"^- (XL\d+)", text, re.M), text


def _tongue(said):
    return "learning:first_language", None, said


async def test_the_typical_mistakes_page_lists_those_of_the_first_language_by_how_to_correct_them(course):
    found, text = await _mistakes(course, _tongue("uk"))
    title, about, body = text.split("\n\n")
    assert title == "# Typical mistakes" and "what to expect, never what this learner did" in " ".join(about.split())
    assert body.split("\n") == [
        "Shown at once, and the learner mends it; until it is taught, only the right form said back:",
        "- XL001 G01 · toy error one",
        "A word or a phrase: corrected once it is taught, until then only the right form said back:",
        "- XL004 · toy error four",
        "A mistake's whole record: grep its id in one page at a time, the first holds the most: "
        "client/programme-items/errors-uk_ru-a1.md, client/programme-items/errors-uk_ru-a1plus.md.", ""]


def _levels(**judged):
    return [("learning:level", skill, level) for skill, level in judged.items()]


@pytest.mark.parametrize("told, beyond_a", [
    (_levels(writing="A1", speaking="B1"), True),                              # the higher of the two that produce
    (_levels(writing="A1", speaking="A2+", reading="B2"), False),
    (_levels(writing="beyond"), True), (_levels(writing="pre_A1"), False),
    ([("frame", None, "B1")], True), ([("frame", None, "B1"), *_levels(speaking="A1")], False),
    ([], False)])                                                              # nobody placed yet: what is met at A1
async def test_the_typical_mistakes_page_goes_by_the_level_the_learner_produces_at_now(course, told, beyond_a):
    assert (await _mistakes(course, _tongue("uk"), *told))[0] == ["XL001", "XL004", *(["XL003"] if beyond_a else [])]


@pytest.mark.parametrize("language, told", [("es", []), ("es", [_tongue("other")]), ("other", [_tongue("uk")])])
async def test_with_no_list_the_typical_mistakes_page_says_why_and_what_to_do(kit_db, language, told):
    course = Course(kit_db)
    await course.open(language)
    found, text = await _mistakes(course, *told)
    assert not found and text.count("\n") == 1 and "first language is not on record yet" in text
    assert "record an error with no `mistake`" in text
    assert MISTAKES in await course.pages.listing(USER, SLUG, "") and f"- {MISTAKES}: " in await course.pages.read(
        USER, SLUG, "index.md")


def test_the_fullest_typical_mistakes_page_of_the_shipped_pack_can_be_viewed_whole():
    parts = parts_of(next(p for p in parse_packs(SHIPPED.packs, load_yaml_text) if p.code == "es"))
    [page] = [p for p in descriptor(SHIPPED).views.pages if p.name == MISTAKES]
    held = {read.name: parts[read.name] for read in page.reads if read.name in parts}
    text = page.render(facts(value("v-1", "learning:language", {"value": "es"}),
                             value("v-2", "learning:first_language", {"value": "ru"}),
                             value("v-3", "learning:level", {"value": "B2"}, key="writing")), PageExtra(parts=held))
    assert text.count("\n- XL") > 100 and len(text.encode("utf-8")) <= VIEW_MAX_BYTES
    assert all(len(line) <= VIEW_MAX_LINE_CHARS for line in text.split("\n"))


NO_SUCH_PART = "the course's own copy of its pack holds no such part"


async def test_the_page_of_a_half_level_the_courses_copy_lacks_says_so_and_when_the_course_gets_it(course):
    """A newer pack with more half-levels is loaded over a course that copied the older one."""
    newer = under(ladder_files("es"), "es")
    registry = CoachingRegistry.build([TypeRegistration(descriptor(replace(SHIPPED, packs=newer)), TypeAssets(TEXTS, TEXTS))])
    pages = ClientPagesService(ProgrammeReader(course.store, registry, {}), course.store, clock=lambda: at(DAY, 600))
    [line] = (await pages.read(USER, SLUG, "programme-items/grammar-c1.md")).split("\n")[1:-1]
    assert NO_SUCH_PART in line and "with the first plan of its next level" in line
    assert "G01 grammar A1" in await pages.read(USER, SLUG, "programme-items/grammar-a1.md")
    held = await pages.listing(USER, SLUG, "programme-items/")
    assert "programme-items/cando-c2plus.md" in held and "programme-items/cando-b2plus.md" not in held


async def test_a_part_the_copy_does_not_name_is_not_asked_of_the_store(course):
    asked = []
    read = course.store.read_pack_part

    async def noted(user_id, slug, copy, part):
        asked.append(part)
        return await read(user_id, slug, copy, part)

    course.store.read_pack_part = noted
    await course.lines("can-dos.md")
    assert asked == ["cando-a1", "cando-a1plus", "cando-a2", "cando-b1", "cando-b1plus"]        # the pack teaches at A2+ too
