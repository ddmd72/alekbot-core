"""The moment playbook loader (`domain/moment_playbook.py`): tables as top folders, subfolders without meaning, unique
file names, the `When:` form, and every refusal naming the path at fault."""
import re

import pytest

from src.domain.exceptions import PlaybookError
from src.domain.moment_name import MomentName, Restriction, RestrictionKind
from src.domain.moment_playbook import MOMENT_TABLES, Moment, load_moment_playbook
from src.domain.ranking import Decision


def _text(when: str = "a step of the goal was reported", body: str = "Mark the step done.\n") -> str:
    return f"When: {when}\n\n{body}"


def test_moments_grades_each_and_events_is_registered_and_never_ranked():
    assert dict(MOMENT_TABLES) == {"moments": Decision.GRADE_EACH, "events": None}


def test_a_playbook_loads_by_table_in_path_order_through_subfolders():
    playbook = load_moment_playbook({
        "moments/step-reported_not-for_area.md": _text(),
        "moments/goal/new-work_for_goal.md": _text("new work came up", "Place it under the goal.\n\nThen ask."),
        "moments/a/b/item-entered_by_owner-message.md": _text("an item was entered  "),
    })
    assert playbook.tables["moments"] == (
        Moment(table="moments", path="playbook/moments/a/b/item-entered_by_owner-message.md",
               name=MomentName("item-entered", input=Restriction(RestrictionKind.ONLY, frozenset({"owner-message"}))),
               when="an item was entered", text="Mark the step done.\n"),
        Moment(table="moments", path="playbook/moments/goal/new-work_for_goal.md",
               name=MomentName("new-work", mode=Restriction(RestrictionKind.ONLY, frozenset(
                   {"goal-dispatcher", "goal-engineer", "goal-shaping", "goal-mapping"}))),
               when="new work came up", text="Place it under the goal.\n\nThen ask."),
        Moment(table="moments", path="playbook/moments/step-reported_not-for_area.md",
               name=MomentName("step-reported", mode=Restriction(RestrictionKind.NOT, frozenset(
                   {"area-standard", "area-topic"}))),
               when="a step of the goal was reported", text="Mark the step done.\n"),
    )
    assert [m.tag for m in playbook.tables["moments"]] == [
        "item-entered_by_owner-message", "new-work_for_goal", "step-reported_not-for_area"]


def test_an_empty_playbook_has_every_registered_table_empty():
    assert dict(load_moment_playbook({}).tables) == {"moments": (), "events": ()}


def test_overlapping_moments_are_allowed():
    playbook = load_moment_playbook({
        "moments/step-reported_not-for_area.md": _text(),
        "moments/step-reported_by_web-search_for_goal-shaping.md": _text(),
    })
    assert len(playbook.tables["moments"]) == 2


@pytest.mark.parametrize("files, path, reason", [
    ({"step-reported.md": _text()}, "step-reported.md", "never at the root"),
    ({"tone/step-reported.md": _text()}, "tone/step-reported.md", "'tone' is not a registered table (moments, events)"),
    ({"moments/index.md": _text()}, "moments/index.md", "an index.md is generated"),
    ({"moments/goal/index.md": _text()}, "moments/goal/index.md", "an index.md is generated"),
    ({"index.md": _text()}, "index.md", "an index.md is generated"),
    ({"moments/step-reported.txt": _text()}, "moments/step-reported.txt", "a moment is a .md file"),
    ({"moments/step-reported_for_area-or-goal.md": _text()}, "moments/step-reported_for_area-or-goal.md",
     "moment name 'step-reported_for_area-or-goal.md'"),
    ({"moments/a/step-reported.md": _text(), "moments/b/step-reported.md": _text()},
     "moments/b/step-reported.md", "the file name is already used by moments/a/step-reported.md"),
])
def test_a_file_outside_the_layout_is_refused(files, path, reason):
    with pytest.raises(PlaybookError, match=re.escape(f"{path}: ")) as refused:
        load_moment_playbook(files)
    assert reason in str(refused.value)


@pytest.mark.parametrize("text", [
    "When: \n\nbody",                       # an empty When line
    "When:x\n\nbody",                       # no space after the colon
    "when: something\n\nbody",              # the word is capitalised
    "something\n\nbody",                    # no When line
    "When: something\nbody",                # no blank line
    "When: something\n \nbody",             # the blank line holds a space
    "When: something\n\n",                  # no text
    "When: something\n\n  \n",              # only whitespace
    "When: something",                      # nothing after the line
    "\nWhen: something\n\nbody",            # the When line is not first
])
def test_a_file_not_in_the_when_form_is_refused(text):
    with pytest.raises(PlaybookError, match=re.escape("moments/step-reported.md: a moment file starts with")):
        load_moment_playbook({"moments/step-reported.md": text})


# -- the `Rank:` line (owner, 2026-12-07): the ranker's long condition, never the bot's ----------------------------------

from src.domain.moment_playbook import bot_text  # noqa: E402

_RANKED = ("When: the roofing felt arrived\n"
           "Rank: the roofing felt for the garden shed was delivered, short or damaged, and the roof work can start\n"
           "\nCheck the felt against the order.\n")


def test_a_rank_line_after_the_when_line_is_parsed_and_the_text_follows_the_blank_line():
    (moment,) = load_moment_playbook({"moments/felt-arrived.md": _RANKED}).tables["moments"]
    assert moment.when == "the roofing felt arrived"
    assert moment.rank == ("the roofing felt for the garden shed was delivered, short or damaged, and the roof work "
                           "can start")
    assert moment.text == "Check the felt against the order.\n"
    assert moment.ranked_when == moment.rank


def test_without_a_rank_line_the_ranker_reads_the_when_line():
    (moment,) = load_moment_playbook({"moments/felt-arrived.md": "When: the felt arrived\n\nCheck it.\n"}).tables[
        "moments"]
    assert (moment.rank, moment.ranked_when, moment.text) == (None, "the felt arrived", "Check it.\n")


@pytest.mark.parametrize("text", [
    "When: x\nRank: y\nbody",               # no blank line after the Rank line
    "When: x\nRank: \n\nbody",              # an empty Rank line
    "When: x\nRank: y\n\n",                 # no text
])
def test_a_rank_line_out_of_form_is_refused(text):
    with pytest.raises(PlaybookError, match=re.escape("moments/felt-arrived.md: a moment file starts with")):
        load_moment_playbook({"moments/felt-arrived.md": text})


def test_a_rank_line_after_the_blank_line_is_text():
    (moment,) = load_moment_playbook({"moments/felt-arrived.md": "When: x\n\nRank: y\n\nbody"}).tables["moments"]
    assert moment.rank is None and moment.text == "Rank: y\n\nbody"


def test_an_event_card_has_no_rank_line():
    with pytest.raises(PlaybookError, match=re.escape("events/worker-result.md: a card of the unranked 'events'")):
        load_moment_playbook({"events/worker-result.md": _RANKED})


def test_the_bot_text_drops_only_the_rank_line():
    assert bot_text(_RANKED) == "When: the roofing felt arrived\n\nCheck the felt against the order.\n"
    plain = "When: the felt arrived\n\nRank: kept as text\n"
    assert bot_text(plain) == plain and bot_text("When: x") == "When: x"


# -- the `List:` line: the list a card is chosen in, never the bot's -----------------------------------------------------

from src.domain.moment_playbook import MOMENT_LISTS  # noqa: E402

_LISTED = "When: the learner tells news\nRank: the message tells news of theirs\nList: learner\n\nIt can carry the talk.\n"


def test_a_list_line_after_the_rank_line_is_the_cards_list_and_never_the_bots():
    (moment,) = load_moment_playbook({"moments/tells-news.md": _LISTED}).tables["moments"]
    assert (moment.card_list, moment.rank, moment.text) == (
        "learner", "the message tells news of theirs", "It can carry the talk.\n")
    assert bot_text(_LISTED) == "When: the learner tells news\n\nIt can carry the talk.\n"
    bare = _LISTED.replace("Rank: the message tells news of theirs\n", "")
    (moment,) = load_moment_playbook({"moments/tells-news.md": bare}).tables["moments"]
    assert (moment.card_list, moment.rank) == ("learner", None) and bot_text(bare) == bot_text(_LISTED)


@pytest.mark.parametrize("text, reason", [
    (_LISTED.replace("List: learner", "List: homework"), "'homework' is not a card list (learner, answer, tutor, lesson)"),
    (_LISTED.replace("List: learner", "List: Learner"), "'Learner' is not a card list"),
    (_LISTED.replace("List: learner", "List: counted"), "'counted' is not a card list"),     # part of `lesson` now
    ("When: x\nList: tutor\nRank: y\n\nbody", "a moment file starts with"),      # the Rank line comes first
    ("When: x\nRank: y\nList: \n\nbody", "a moment file starts with"),           # an empty List line
    ("When: x\nRank: y\nList: tutor\nbody", "a moment file starts with"),        # no blank line after it
])
def test_an_unknown_or_misplaced_list_line_refuses_the_tree(text, reason):
    assert MOMENT_LISTS == ("learner", "answer", "tutor", "lesson")
    with pytest.raises(PlaybookError, match=re.escape("moments/tells-news.md: ")) as refused:
        load_moment_playbook({"moments/tells-news.md": text})
    assert reason in str(refused.value)


def test_an_event_card_has_no_list_line():
    with pytest.raises(PlaybookError, match=re.escape("the unranked 'events' table has no 'List:' line")):
        load_moment_playbook({"events/worker-result.md": "When: x\nList: tutor\n\nbody"})


# -- the `Title:` and `Added:` lines: the ranking's alone ------------------------------------------------------------------

_TITLED = "Title: The answer is short.\nWhen: the answer is short\nList: answer\nAdded: It was short.\n\nAsk for more.\n"


def test_an_added_line_is_the_cards_sentence_and_never_the_bots():
    (moment,) = load_moment_playbook({"moments/short-answer.md": _TITLED}).tables["moments"]
    assert (moment.title, moment.said_of_subject, moment.card_list, moment.added, moment.text) == (
        "The answer is short.", "is short", "answer", "It was short.", "Ask for more.\n")
    assert bot_text(_TITLED) == "When: the answer is short\n\nAsk for more.\n"
    (plain,) = load_moment_playbook({"moments/short-answer.md": _TITLED.replace("Added: It was short.\n", "")}).tables["moments"]
    assert plain.added is None and plain.title == moment.title


@pytest.mark.parametrize("text, reason", [
    (_TITLED.replace("Title: The answer is short.\n", ""), "an 'Added:' line is one sentence, in a card with a 'Title:'"),
    (_TITLED.replace("It was short.", "short"), "an 'Added:' line is one sentence"),
    (_TITLED.replace("It was short.", ""), "a moment file starts with"),
    (_TITLED.replace("List: answer\nAdded: It was short.\n", "Added: It was short.\nList: answer\n"), "a moment file starts with"),
    (_TITLED.replace("List: answer\nAdded: It was short.\n", ""), "a title is one sentence about the subject"),
    (_TITLED.replace("The answer is", "The tutor is"), "a title is one sentence about the subject of the card's list (The answer)"),
])
def test_a_title_or_an_added_line_out_of_its_form_refuses_the_tree(text, reason):
    with pytest.raises(PlaybookError, match=re.escape("moments/short-answer.md: ")) as refused:
        load_moment_playbook({"moments/short-answer.md": text})
    assert reason in str(refused.value)


@pytest.mark.parametrize("head", ["Title: x.\nWhen: x\n", "When: x\nAdded: X.\n"])
def test_an_event_card_has_neither_line(head):
    with pytest.raises(PlaybookError, match="a card of the unranked 'events' table has no '(Title|Added):' line"):
        load_moment_playbook({"events/worker-result.md": f"{head}\nbody"})
