"""A Learning project's phrase sheet (`domain/coaching_types/learning/phrase_sheet.py`): code renders it from words.md,
byte for byte, each
phrase on its line and its meaning under it, under a title line; a dropped word is never on it; a lesson's sheet holds
only the latest lesson's lesson-origin phrases; a topic's sheet is grouped by block; the sheet goes out as a file
delivery item. The words file is written by the record tool itself, so the lines are the ones production keeps."""
from datetime import date, timedelta

from src.adapters.filesystem_project_template_loader import load_project_packages
from src.composition.project_setup import PROJECT_PACKAGES_ROOT
from src.domain.coaching_types.learning.learner_record_write import write_learner_record
from src.domain.coaching_types.learning.phrase_sheet import (
    block_sheet,
    ids_sheet,
    lesson_sheet,
    read_sheet_phrases,
    sheet_delivery_item,
    topic_sheet,
)
from src.domain.project_template import ProjectType, RegistryRole
from src.domain.coaching_types.learning.topic_map import read_blocks, read_phrases

DAY = date(2026, 3, 2)
TEMPLATE = load_project_packages(PROJECT_PACKAGES_ROOT).compose("vokabeln", ProjectType.LEARNING, [])
WORDS = TEMPLATE.ledgers_with_role(RegistryRole.WORDS)[0]
BLOCKS = TEMPLATE.ledgers_with_role(RegistryRole.BLOCKS)[0]
TOPICS = ("B1 · Topic one · Block one · open\nB2 · Topic one · Block two · open\n"
          "B3 · Topic two · Block three · open\n")


def _add(text: str, word: str, meaning: str = "", block: str = "", today: date = DAY, origin: str = "lesson",
         **args) -> str:
    out = write_learner_record(TEMPLATE, WORDS, text, "", {"op": "add", "word": word, "meaning": meaning,
                                                           "block": block, **args},
                               today=today, blocks_text=TOPICS, origin=origin)
    assert out.written, out.message
    return out.text


def _phrases(text: str):
    return read_sheet_phrases(WORDS, text), read_phrases(WORDS, text), read_blocks(BLOCKS, TOPICS)


def test_a_lesson_sheet_is_the_title_line_then_each_phrase_and_its_meaning_under_it_as_words_md_holds_them():
    text = _add("", "phrase one — é, ¿ñ?", "meaning one (lit. «one»)", "B1")
    text = _add(text, "phrase two", "meaning two", "B1")
    text = _add(text, "phrase three", "", "B1")                         # no meaning: the phrase line alone
    phrases, clocks, blocks = _phrases(text)
    sheet = lesson_sheet(phrases, clocks, blocks)
    assert sheet is not None and sheet.title == "Topic one · Block one · 2026-03-02"
    assert sheet.filename == "phrases-B1-2026-03-02.md"
    assert sheet.content == "\n".join([
        "# Topic one · Block one · 2026-03-02", "",
        "phrase one — é, ¿ñ?", "meaning one (lit. «one»)", "",
        "phrase two", "meaning two", "",
        "phrase three", "",
    ])
    assert [p.record_id for p in sheet.phrases] == ["W1", "W2", "W3"]
    assert sheet.lesson is not None and (sheet.lesson.block_id, sheet.lesson.day) == ("B1", DAY)


def test_a_lesson_sheet_holds_only_the_latest_lesson_of_lesson_origin_and_never_a_dropped_word():
    text = _add("", "phrase old", "meaning old", "B1", today=DAY - timedelta(days=1))   # yesterday's lesson
    text = _add(text, "phrase one", "meaning one", "B2")
    text = _add(text, "phrase call", "meaning call", "B2", origin="call")              # a call review's word
    text = _add(text, "phrase life", "meaning life")                                   # no block: no lesson
    text = _add(text, "phrase two", "meaning two", "B2")
    dropped = write_learner_record(TEMPLATE, WORDS, text, "", {"op": "drop", "id": "W5", "measure": "the learner asked"},
                                   today=DAY)
    assert dropped.written
    phrases, clocks, blocks = _phrases(dropped.text)
    sheet = lesson_sheet(phrases, clocks, blocks)
    assert sheet is not None and [p.record_id for p in sheet.phrases] == ["W2"]
    assert "phrase two" not in sheet.content and "phrase call" not in sheet.content
    older = lesson_sheet(phrases, clocks, blocks, "B1")                                # a block's latest lesson
    assert older is not None and [p.word for p in older.phrases] == ["phrase old"]
    assert older.title == "Topic one · Block one · 2026-03-01"
    assert lesson_sheet(phrases, clocks, blocks, "B3") is None                         # a block never taught


def test_a_block_sheet_holds_every_phrase_of_the_block_and_a_topic_sheet_groups_them_by_block():
    text = _add("", "phrase one", "meaning one", "B2")
    text = _add(text, "phrase two", "meaning two", "B1", today=DAY - timedelta(days=1))
    text = _add(text, "phrase call", "meaning call", "B1", origin="call")
    text = _add(text, "phrase three", "meaning three", "B3")
    phrases, _, blocks = _phrases(text)
    block = block_sheet(blocks[0], phrases)
    assert block is not None and block.title == "Topic one · Block one" and block.lesson is None
    assert block.filename == "phrases-B1.md" and [p.word for p in block.phrases] == ["phrase two", "phrase call"]
    topic = topic_sheet([b for b in blocks if b.topic == "Topic one"], phrases)
    assert topic is not None and topic.content == "\n".join([
        "# Topic one", "",
        "## Block one", "", "phrase two", "meaning two", "", "phrase call", "meaning call", "",
        "## Block two", "", "phrase one", "meaning one", "",
    ])
    assert block_sheet(blocks[2], ()) is None


def test_a_set_of_words_takes_the_title_they_share_and_skips_a_dropped_one():
    text = _add("", "phrase one", "meaning one", "B1")
    text = _add(text, "phrase two", "meaning two", "B2")
    text = _add(text, "phrase three", "meaning three", "B3")
    text = _add(text, "phrase life", "meaning life")
    dropped = write_learner_record(TEMPLATE, WORDS, text, "", {"op": "drop", "id": "W2", "measure": "the learner asked"},
                                   today=DAY)
    phrases, _, blocks = _phrases(dropped.text)
    one_block = ids_sheet(["W1", "W2"], phrases, blocks, DAY)                          # W2 is dropped
    assert one_block is not None and one_block.title == "Topic one · Block one"
    assert [p.record_id for p in one_block.phrases] == ["W1"]
    assert ids_sheet(["W1"], read_sheet_phrases(WORDS, text), blocks, DAY).title == "Topic one · Block one"
    one_topic = ids_sheet(["W2", "W1"], read_sheet_phrases(WORDS, text), blocks, DAY)
    assert one_topic is not None and one_topic.title == "Topic one"
    assert [p.record_id for p in one_topic.phrases] == ["W1", "W2"]                     # id order
    mixed = ids_sheet(["W3", "W4"], phrases, blocks, DAY)
    assert mixed is not None and mixed.title == "Phrases · 2026-03-02" and mixed.filename == "phrases-2026-03-02.md"
    assert ids_sheet(["W2"], phrases, blocks, DAY) is None                             # only a dropped word


def test_the_sheet_goes_out_as_a_file_item_the_chat_handler_uploads():
    phrases, clocks, blocks = _phrases(_add("", "phrase one", "meaning one", "B1"))
    sheet = lesson_sheet(phrases, clocks, blocks)
    assert sheet is not None
    item = sheet_delivery_item(sheet)
    assert item.type == "rich_content" and item.data["content_type"] == "file"
    assert item.data["data"] == {"filename": sheet.filename, "title": sheet.title, "content": sheet.content}
