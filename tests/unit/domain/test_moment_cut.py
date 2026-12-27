"""The cut (`domain/moment_cut.py`): per dimension (absent / only / not, a type shorthand), ordering, key uniqueness,
the contour's mode-type check, the chain phrase and the chain as a ranking item."""
import pytest

from src.domain.moment_cut import Chain, Contour, chain_item, chain_phrase, cut, mode_allows
from src.domain.moment_playbook import MomentPlaybook, load_moment_playbook
from src.domain.moment_vocabulary import ContourType
from src.domain.ranking import RankingItem

HOUSEHOLD = Contour(path=("Household",), type=ContourType.AREA, mode="area-standard")
SHED = Contour(path=("Household", "Garden shed"), type=ContourType.GOAL, mode="goal-dispatcher")
PLAN = Contour(path=("Garden plan 2026/27",), type=ContourType.GOAL, mode="goal-shaping")
CONTOURS = (HOUSEHOLD, SHED, PLAN)


def _playbook(*file_names: str) -> MomentPlaybook:
    return load_moment_playbook({f"moments/{n}": f"When: {n} applies\n\nText of {n}." for n in file_names})


def _hits(playbook: MomentPlaybook, input_value: str) -> list[tuple[str, str]]:
    return [(c.contour.path[-1], c.moment.tag) for c in cut(playbook, "moments", CONTOURS, input_value)]


class TestCut:
    @pytest.mark.parametrize("file_name, input_value, contours", [
        ("step-reported.md", "web-search", ["Household", "Garden shed", "Garden plan 2026/27"]),
        ("step-reported_by_web-search.md", "web-search", ["Household", "Garden shed", "Garden plan 2026/27"]),
        ("step-reported_by_web-search.md", "file-read", []),
        ("step-reported_not-by_web-search.md", "web-search", []),
        ("step-reported_not-by_web-search.md", "owner-message", ["Household", "Garden shed", "Garden plan 2026/27"]),
        ("step-reported_for_goal-shaping.md", "owner-message", ["Garden plan 2026/27"]),
        ("step-reported_not-for_goal-shaping.md", "owner-message", ["Household", "Garden shed"]),
        ("step-reported_for_goal.md", "owner-message", ["Garden shed", "Garden plan 2026/27"]),
        ("step-reported_not-for_area.md", "owner-message", ["Garden shed", "Garden plan 2026/27"]),
        ("step-reported_for_area.md", "owner-message", ["Household"]),
        ("step-reported_by_worker-result_for_goal-dispatcher-or-area-standard.md", "worker-result",
         ["Household", "Garden shed"]),
        ("step-reported_by_worker-result_for_goal-dispatcher-or-area-standard.md", "specialist-answer", []),
    ])
    def test_each_dimension_cuts_on_its_own(self, file_name, input_value, contours):
        assert [path for path, _ in _hits(_playbook(file_name), input_value)] == contours

    def test_chains_come_in_contour_order_then_moment_path_order_with_unique_stable_keys(self):
        playbook = _playbook("step-reported_not-for_area.md", "item-entered.md", "new-work_for_area.md")
        chains = cut(playbook, "moments", CONTOURS, "owner-message")
        assert [(c.contour, c.moment.tag, c.key) for c in chains] == [
            (HOUSEHOLD, "item-entered", "c0:item-entered"),
            (HOUSEHOLD, "new-work_for_area", "c0:new-work_for_area"),
            (SHED, "item-entered", "c1:item-entered"),
            (SHED, "step-reported_not-for_area", "c1:step-reported_not-for_area"),
            (PLAN, "item-entered", "c2:item-entered"),
            (PLAN, "step-reported_not-for_area", "c2:step-reported_not-for_area"),
        ]
        assert cut(playbook, "moments", CONTOURS, "owner-message") == chains

    def test_two_contours_with_the_same_path_and_mode_get_different_keys(self):
        chains = cut(_playbook("item-entered.md"), "moments", (SHED, SHED), "owner-message")
        assert [c.key for c in chains] == ["c0:item-entered", "c1:item-entered"]

    def test_an_empty_table_or_no_contour_gives_no_chain(self):
        assert cut(_playbook(), "moments", CONTOURS, "web-search") == ()
        assert cut(_playbook("item-entered.md"), "moments", (), "web-search") == ()

    def test_an_unknown_input_is_refused(self):
        with pytest.raises(ValueError, match="'rumour' is not an input"):
            cut(_playbook("item-entered.md"), "moments", CONTOURS, "rumour")


class TestModeAllows:
    @pytest.mark.parametrize("file_name, contour, allowed", [
        # A contour without a mode: its type is its value, named by a list that holds every mode of the type.
        ("m.md", Contour(("Garden shed",), ContourType.GOAL), True),
        ("m_for_goal.md", Contour(("Garden shed",), ContourType.GOAL), True),
        ("m_for_goal-shaping.md", Contour(("Garden shed",), ContourType.GOAL), False),
        ("m_for_area.md", Contour(("Garden shed",), ContourType.GOAL), False),
        ("m_for_goal-or-area-topic.md", Contour(("Garden shed",), ContourType.GOAL), True),
        ("m_not-for_area.md", Contour(("Garden shed",), ContourType.GOAL), True),
        ("m_not-for_goal.md", Contour(("Garden shed",), ContourType.GOAL), False),
        ("m_not-for_goal-shaping.md", Contour(("Garden shed",), ContourType.GOAL), True),
        ("m_not-for_goal-dispatcher-or-area.md", Contour(("Garden shed",), ContourType.GOAL), True),
        ("m_for_area.md", Contour(("Household",), ContourType.AREA), True),
        ("m_not-for_area-topic.md", Contour(("Household",), ContourType.AREA), True),
        ("m_not-for_goal-shaping-or-area.md", Contour(("Household",), ContourType.AREA), False),
        # A contour with a mode: the restriction must allow that mode.
        ("m_for_goal-shaping.md", PLAN, True),
        ("m_for_goal-shaping.md", SHED, False),
        ("m_not-for_goal-shaping.md", SHED, True),
        ("m_not-for_goal-shaping.md", PLAN, False),
        ("m.md", HOUSEHOLD, True),
    ])
    def test_mode_allows(self, file_name, contour, allowed):
        [moment] = _playbook(file_name).tables["moments"]
        assert mode_allows(moment.name.mode, contour) is allowed

    def test_the_cut_applies_the_rule_to_a_contour_without_a_mode(self):
        shed = Contour(("Household", "Garden shed"), ContourType.GOAL)
        playbook = _playbook("item-entered_for_goal.md", "new-work_for_goal-dispatcher.md", "step-reported.md",
                             "next-step_not-for_goal-shaping.md", "stall_not-for_goal.md")
        assert [c.moment.tag for c in cut(playbook, "moments", (shed,), "web-search")] == [
            "item-entered_for_goal", "next-step_not-for_goal-shaping", "step-reported"]


class TestContour:
    @pytest.mark.parametrize("path, type_, mode, message", [
        (("Household",), ContourType.AREA, "goal-dispatcher", "'goal-dispatcher' is not of the area type"),
        (("Garden shed",), ContourType.GOAL, "area-topic", "'area-topic' is not of the goal type"),
        (("Garden shed",), ContourType.GOAL, "goal", "'goal' is not a mode"),
        ((), ContourType.GOAL, "goal-dispatcher", "empty path"),
        ((), ContourType.GOAL, None, "empty path"),
    ])
    def test_an_invalid_contour_is_refused(self, path, type_, mode, message):
        with pytest.raises(ValueError, match=message):
            Contour(path=path, type=type_, mode=mode)


class TestChainPhrase:
    @pytest.mark.parametrize("contour, input_value, phrase", [
        (SHED, "web-search", "`Household → Garden shed` (goal, dispatcher) · web search result · step reported"),
        (HOUSEHOLD, "owner-message", "`Household` (area, standard) · owner message · step reported"),
        (PLAN, "file-read", "`Garden plan 2026/27` (goal, shaping) · file read in the turn · step reported"),
        (Contour(("Household", "Garden shed"), ContourType.GOAL), "web-search",
         "`Household → Garden shed` (goal) · web search result · step reported"),
        (Contour(("Household",), ContourType.AREA), "owner-message", "`Household` (area) · owner message · step reported"),
    ])
    def test_the_phrase_names_the_contour_the_input_and_the_moment(self, contour, input_value, phrase):
        moment = _playbook("step-reported.md").tables["moments"][0]
        assert chain_phrase(Chain(contour=contour, moment=moment, key="k"), input_value) == phrase

    def test_a_moment_part_with_or_reads_as_words(self):
        moment = _playbook("spawn-or-absorb-goal_for_goal.md").tables["moments"][0]
        assert chain_phrase(Chain(SHED, moment, "k"), "worker-result") == (
            "`Household → Garden shed` (goal, dispatcher) · outside worker's result · spawn or absorb goal")

    def test_chain_item_carries_the_key_the_phrase_and_the_when_line(self):
        [chain] = cut(_playbook("step-reported_for_goal-dispatcher.md"), "moments", CONTOURS, "specialist-answer")
        assert chain_item(chain, "specialist-answer") == RankingItem(
            key="c1:step-reported_for_goal-dispatcher",
            name="`Household → Garden shed` (goal, dispatcher) · specialist's answer · step reported",
            fits_when="step-reported_for_goal-dispatcher.md applies",
        )


import pytest as _pytest  # noqa: E402


@_pytest.mark.parametrize("suffix, allowed", [
    ("", True), ("_for_goal", False), ("_not-for_area", True), ("_for_area", False),
    ("_not-for_goal-shaping", True), ("_for_goal-shaping-or-area-topic", False),
])
@_pytest.mark.parametrize("type_value", ["work", "case"])
def test_a_contour_without_modes_is_allowed_by_any_and_not_and_refused_by_only(suffix, allowed, type_value):
    from src.domain.moment_cut import Contour, mode_allows
    from src.domain.moment_name import parse_moment_name
    from src.domain.moment_vocabulary import ContourType
    restriction = parse_moment_name(f"m{suffix}.md").mode
    assert mode_allows(restriction, Contour(("p1",), ContourType(type_value))) is allowed


@_pytest.mark.parametrize("suffix, value, none_allowed, value_allowed", [
    ("", "web-search", True, True),
    ("_by_web-search", "web-search", False, True),
    ("_by_web-search", "file-read", False, False),
    ("_not-by_web-search", "web-search", True, False),
    ("_not-by_web-search", "file-read", True, True),
])
def test_input_allows_table(suffix, value, none_allowed, value_allowed):
    from src.domain.moment_cut import input_allows
    from src.domain.moment_name import parse_moment_name
    restriction = parse_moment_name(f"m{suffix}.md").input
    assert input_allows(restriction, None) is none_allowed
    assert input_allows(restriction, value) is value_allowed


def test_cut_for_an_input_without_a_value_keeps_only_moments_not_restricted_to_a_list():
    playbook = _playbook("a-moment_by_owner-message.md", "b-moment_not-by_web-search.md", "c-moment.md")
    assert [c.moment.tag for c in cut(playbook, "moments", (SHED,), None)] == ["b-moment_not-by_web-search", "c-moment"]


def test_cut_for_an_input_without_a_value_reaches_exactly_these_moments_of_the_shipped_tree():
    """Pins which shipped moments an input the vocabulary has no word for reaches on each contour, in cut order: those
    without an input `only` list, then cut by the contour's mode (the rule itself is the test above). It goes red, on
    purpose, when the cards change: then re-pin it."""
    from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    every_contour = ["bot-statement-wrong", "deadline-missed", "harm-now", "notice-arrived", "outside-demand",
                     "outside-overdue", "owner-already-acted", "question-answered", "quotes-to-compare",
                     "requirements-conflict", "sources-disagree", "spin-off-needed", "step-seen-done_not-by_owner-message",
                     "unfamiliar-field"]
    goal = ["date-near_for_goal", "failed-again_for_goal", "goal-in-doubt_for_goal", "plan-failing_for_goal",
            "premise-changed_for_goal"]
    by_mode = {
        "Household": ["failed-again_for_area-standard", "repair-or-replace_for_area-standard",
                      "rule-changed_for_area-standard"],
        "Garden shed": goal + ["mode-no-longer-fits_for_goal-dispatcher"],
        "Garden plan 2026/27": goal + ["mode-no-longer-fits_for_goal-shaping"],
    }
    expected = [(c.path[-1], tag) for c in CONTOURS for tag in sorted(every_contour + by_mode[c.path[-1]])]
    got = [(c.contour.path[-1], c.moment.tag) for c in cut(load_moment_playbook(files), "moments", CONTOURS, None)]
    assert got == expected


def test_chain_phrase_with_equals_chain_phrase_for_the_vocabulary_phrase():
    from src.domain.moment_cut import chain_item_with, chain_phrase_with
    from src.domain.moment_vocabulary import INPUTS
    chain = cut(_playbook("step-reported.md"), "moments", (SHED,), "web-search")[0]
    assert chain_phrase_with(chain, INPUTS["web-search"].phrase) == chain_phrase(chain, "web-search")
    assert chain_item_with(chain, "reminder fallen due").name.split(" · ")[1] == "reminder fallen due"
    assert chain_item_with(chain, INPUTS["web-search"].phrase) == chain_item(chain, "web-search")


def test_the_ranker_reads_the_rank_line_when_a_card_has_one_and_the_when_line_otherwise():
    playbook = load_moment_playbook({
        "moments/felt-arrived.md": "When: the felt arrived\nRank: the roofing felt for the shed was delivered\n\nCheck.",
        "moments/step-reported.md": "When: a step was reported\n\nMark it.",
    })
    felt, step = cut(playbook, "moments", (SHED,), "web-search")
    assert chain_item(felt, "web-search").fits_when == "the roofing felt for the shed was delivered"
    assert chain_item(step, "web-search").fits_when == "a step was reported"


# --- a type that gets only its own cards (Learning) ------------------------------------------------------------------

WORDS_STAGE = Contour(path=("Vokabeln",), type=ContourType.LEARNING, mode="learning-words")


@pytest.mark.parametrize("file_name, reaches_learning", [
    ("step-reported.md", False),                                  # a general card: never on a Learning contour
    ("step-reported_by_owner-message.md", False),
    ("step-reported_not-for_goal.md", False),                     # a `not` list is no own card
    ("step-reported_for_goal-dispatcher.md", False),
    ("step-reported_for_learning.md", True),
    ("step-reported_for_learning-words.md", True),
    ("step-reported_for_learning-grammar.md", False),             # another stage of the type
    ("step-reported_for_goal-dispatcher-or-learning-words.md", True),
])
def test_a_learning_contour_gets_only_cards_whose_only_list_names_its_mode(file_name, reaches_learning):
    chains = cut(_playbook(file_name), "moments", (WORDS_STAGE, SHED), "owner-message")
    assert (WORDS_STAGE in {c.contour for c in chains}) is reaches_learning


def test_the_general_cards_still_reach_goal_and_area_beside_a_learning_contour():
    chains = cut(_playbook("step-reported.md", "step-reported_not-for_goal.md"), "moments",
                 (WORDS_STAGE, HOUSEHOLD, SHED), "owner-message")
    assert [(c.contour.path[-1], c.moment.tag) for c in chains] == [
        ("Household", "step-reported"), ("Household", "step-reported_not-for_goal"), ("Garden shed", "step-reported")]


def test_a_learning_contour_without_a_mode_takes_only_a_card_for_the_whole_type():
    bare = Contour(path=("Vokabeln",), type=ContourType.LEARNING)
    assert mode_allows(_playbook("step-reported_for_learning.md").tables["moments"][0].name.mode, bare)
    assert not mode_allows(_playbook("step-reported_for_learning-words.md").tables["moments"][0].name.mode, bare)
    assert not mode_allows(_playbook("step-reported.md").tables["moments"][0].name.mode, bare)


def test_no_shipped_general_card_reaches_a_learning_contour():
    from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    chains = cut(load_moment_playbook(files), "moments", (WORDS_STAGE,), "owner-message")
    assert all("learning-words" in c.moment.name.mode.values for c in chains), chains
    # The leech card's name parses (the texts lane writes the card): an `only` list of every Learning mode.
    leech = _playbook("word-leech_by_code-signal_for_learning.md").tables["moments"][0]
    assert leech.name.input.values == {"code-signal"} and mode_allows(leech.name.mode, WORDS_STAGE)


@pytest.mark.parametrize("tag", [
    "they-switched-language_by_owner-message_for_learning",
    "avoids-people_by_owner-message_for_learning",
    "wants-another-method_by_owner-message_for_learning",
])
def test_a_shipped_learner_message_card_reaches_every_learning_stage_and_no_goal_or_area(tag):
    from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    playbook = load_moment_playbook(files)
    (card,) = [m for m in playbook.tables["moments"] if m.tag == tag]
    assert card.rank, tag                                       # a ranked owner-message card carries its Rank line
    stages = tuple(Contour(path=(f"Stage {mode}",), type=ContourType.LEARNING, mode=mode) for mode in (
        "learning-words", "learning-sentences", "learning-grammar", "learning-independent"))
    reached = [c.contour for c in cut(playbook, "moments", (*stages, *CONTOURS), "owner-message") if c.moment.tag == tag]
    assert reached == list(stages)
    assert not [c for c in cut(playbook, "moments", stages, "code-signal") if c.moment.tag == tag]


def test_the_shipped_card_for_a_word_from_life_reaches_a_learning_contour_only_on_the_learners_message():
    from src.adapters.filesystem_moment_playbook_loader import MOMENT_PLAYBOOK_PACKAGE_ROOT, load_moment_files
    files, _ = load_moment_files(MOMENT_PLAYBOOK_PACKAGE_ROOT)
    playbook = load_moment_playbook(files)
    tag = "word-from-life_by_owner-message_for_learning"
    reached = {c.contour.path[-1] for c in cut(playbook, "moments", (WORDS_STAGE, HOUSEHOLD, SHED), "owner-message")
               if c.moment.tag == tag}
    assert reached == {"Vokabeln"}
    assert not [c for c in cut(playbook, "moments", (WORDS_STAGE,), "code-signal") if c.moment.tag == tag]
    card = next(m for m in playbook.tables["moments"] if m.tag == tag)
    assert chain_item(next(c for c in cut(playbook, "moments", (WORDS_STAGE,), "owner-message") if c.moment.tag == tag),
                      "owner-message").fits_when.startswith("The learner brings a single word, phrase or sign")
    assert card.name.input.values == {"owner-message"}


@pytest.mark.parametrize("file_name, modes", [
    ("step-reported_for_learning.md", {None, "learning-words"}),
    ("step-reported_for_learning-or-learning-assessment.md", {None, "learning-words", "learning-assessment"}),
    ("step-reported_for_learning-assessment.md", {"learning-assessment"}),
    ("step-reported.md", set()),
])
def test_a_card_reaches_an_assessment_only_when_its_name_lists_it(file_name, modes):
    mode = _playbook(file_name).tables["moments"][0].name.mode
    assert {m for m in (None, "learning-words", "learning-assessment")
            if mode_allows(mode, Contour(path=("Vokabeln",), type=ContourType.LEARNING, mode=m))} == modes
