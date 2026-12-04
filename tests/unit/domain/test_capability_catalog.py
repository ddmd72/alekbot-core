"""The capability catalog's model and renderer (`src/domain/capability_catalog.py`): what a feature renders into, and
which catalogs are refused before they reach an answer."""
import pytest

from src.domain.capability_catalog import CapabilityCatalog, Feature, guide_place, render_markdown
from src.locales.user_guide import guide_for

_GUIDE = guide_for("en")


def _catalog(*features: Feature) -> CapabilityCatalog:
    return CapabilityCatalog(title="Catalog", intro="What it is for.", cabinet="Cabinet", where_label="Where",
                             commands_label="Commands", guide_label="How to work with it: guide →",
                             features=features)


def test_a_feature_renders_its_facts_paths_commands_and_guide_places_in_that_order():
    feature = Feature(id="memory", title="Memory", what=("First fact.", "Second fact."),
                      where=("Memory", "Settings → Security → Memory PIN"), commands=("$memory save CODE", "$consolidate"),
                      guide=("memory", "memory/questions"), intents=("search_memory",))
    text = render_markdown(_catalog(feature), _GUIDE)
    head, body = text.split("\n\n---\n\n")
    assert head == "*Catalog*\n\nWhat it is for."
    memory = next(s for s in _GUIDE.sections if s.id == "memory")
    questions = next(sub for sub in memory.subsections() if sub.id == "questions")
    assert body.splitlines() == [
        "*Memory*",
        "- First fact.",
        "- Second fact.",
        "Where: Cabinet → Memory; Cabinet → Settings → Security → Memory PIN",
        "Commands: `$memory save CODE`, `$consolidate`",
        f"How to work with it: guide → {memory.topic}; {memory.topic} › {questions.title}",
    ]
    assert "search_memory" not in text


def test_a_feature_without_paths_commands_or_guide_renders_only_its_facts():
    body = render_markdown(_catalog(Feature(id="calc", title="Calculations", what=("Exact sums.",))), _GUIDE)
    assert body.split("\n\n---\n\n")[1] == "*Calculations*\n- Exact sums."


def test_features_are_separated_by_a_rule():
    text = render_markdown(_catalog(Feature(id="a", title="A", what=("a.",)), Feature(id="b", title="B", what=("b.",))),
                           _GUIDE)
    assert text.count("\n\n---\n\n") == 2


@pytest.mark.parametrize("to", ["nowhere", "memory/nowhere", "nowhere/questions"])
def test_a_guide_target_that_names_nothing_is_refused(to):
    with pytest.raises(ValueError, match="does not exist"):
        guide_place(_GUIDE, to)
    with pytest.raises(ValueError, match="does not exist"):
        render_markdown(_catalog(Feature(id="a", title="A", what=("a.",), guide=(to,))), _GUIDE)


@pytest.mark.parametrize("features, reason", [
    ((Feature(id="Bad id", title="A", what=("a.",)),), "is not"),
    ((Feature(id="a", title="A", what=("a.",)), Feature(id="a", title="B", what=("b.",))), "repeats"),
    ((Feature(id="a", title="A", what=()),), "says nothing"),
])
def test_a_malformed_catalog_is_refused(features, reason):
    with pytest.raises(ValueError, match=reason):
        _catalog(*features)
