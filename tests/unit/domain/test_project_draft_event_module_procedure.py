"""A module attached or removed between folds reaches the model through the turn after the press, the same way a saved
owner text does (`domain.project_draft_event.module_procedure`): the project block's procedure takes a module's agent
text only at the next fold, so the frame of a done attach quotes the text as in force for the rest of the session, and
the frame of a done detach quotes the part of project_skill that no longer applies. Only when the module's name enters
or leaves the project; never for a refusal or another kind."""
import pytest

from src.domain.project import AttachedModule
from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind, SaveOutcome
from src.domain.project_draft_event import DraftEventResult, draft_event, module_procedure
from src.domain.project_prompt import own_text
from src.domain.project_proposal import ModulePayload
from tests.support.project_draft_events import HERE, SHED, SLUG, USER, draft
from tests.support.project_text_world import PACKAGES

LEARNING = AttachedModule(name="learning")
TOOLS = AttachedModule(name="catalogue", params={"kind": "tools"})
SOURCES = AttachedModule(name="catalogue", params={"kind": "sources"})
LEARNING_TEXT = PACKAGES.module_package("learning").agent_text
CATALOGUE_TEXT = PACKAGES.module_package("catalogue").agent_text


def _module_draft(kind: ProjectDraftKind, module: AttachedModule, expected) -> ProjectDraft:
    return ProjectDraft(user_id=USER, slug=SLUG, kind=kind, origin=DraftOrigin.MODEL, reason="The shed needs it.",
                        generation=0, payload=ModulePayload(module=module, expected=list(expected), channel_id=SHED,
                                                            origin=HERE))


def _done(d: ProjectDraft):
    return draft_event(d, "ab12", DraftEventResult.DONE, SaveOutcome.APPLIED.value, "", PACKAGES)


def test_an_attach_of_a_new_module_quotes_its_procedure_as_in_force_for_the_session():
    event = _done(_module_draft(ProjectDraftKind.ATTACH, LEARNING, [TOOLS]))
    assert (event.module, event.module_text) == ("learning", LEARNING_TEXT)
    frame = event.frame()
    assert frame.startswith(f"[System: project {SLUG} — the owner pressed Save on proposal ab12 (attach): done\n")
    assert "The procedure module learning adds to this project is quoted below" in frame
    assert "until then project_skill in them does not hold it" in frame
    assert "follow it together with project_skill." in frame
    assert frame.endswith(f"\n'''\n{own_text(LEARNING_TEXT)}\n''']")


def test_a_detach_of_the_last_module_of_its_name_quotes_the_part_that_no_longer_applies():
    event = _done(_module_draft(ProjectDraftKind.DETACH, TOOLS, [LEARNING, TOOLS]))
    assert (event.module, event.module_text) == ("catalogue:kind=tools", CATALOGUE_TEXT)
    frame = event.frame()
    assert "(detach): done\nThe procedure module catalogue:kind=tools added to this project no longer applies." in frame
    assert "do not follow that part of project_skill." in frame
    assert frame.endswith(f"\n'''\n{own_text(CATALOGUE_TEXT)}\n''']")


@pytest.mark.parametrize("kind, module, expected", [
    (ProjectDraftKind.ATTACH, SOURCES, [TOOLS]),               # a second catalogue: its procedure is already in force
    (ProjectDraftKind.DETACH, TOOLS, [TOOLS, SOURCES]),        # another catalogue stays: its procedure still applies
], ids=["attach-same-name", "detach-name-stays"])
def test_no_procedure_when_the_modules_name_neither_enters_nor_leaves(kind, module, expected):
    d = _module_draft(kind, module, expected)
    assert module_procedure(d, PACKAGES) is None
    event = _done(d)
    assert (event.module, event.module_text) == ("", None)
    assert event.frame() == f"[System: project {SLUG} — the owner pressed Save on proposal ab12 ({kind.value}): done]"


def test_a_refusal_another_kind_or_no_packages_carries_no_procedure():
    attach = _module_draft(ProjectDraftKind.ATTACH, LEARNING, [])
    refused = draft_event(attach, "ab12", DraftEventResult.REFUSED, "stale", "", PACKAGES)
    assert refused.module_text is None and refused.frame().endswith("(attach): refused]")
    assert draft_event(attach, "ab12", DraftEventResult.DONE, "applied", "").module_text is None
    assert module_procedure(draft(ProjectDraftKind.RENAME), PACKAGES) is None
    unknown = _module_draft(ProjectDraftKind.ATTACH, AttachedModule(name="no-such-module"), [])
    assert module_procedure(unknown, PACKAGES) is None
