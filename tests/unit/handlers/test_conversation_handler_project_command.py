"""`$project` in ConversationHandler (PROJECT_CHANNELS_RFC §5.6): the platform gate, parse errors, the service's reply
lines rendered in one message, and every `PROJECT_*` text formatting with its documented fields in four languages."""
from typing import Any, List, Optional, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.language import LanguageCode
from src.domain.messaging import MessageContext
from src.domain.project_command import ProjectCommand, ProjectCommandKind, ProjectReply
from src.domain.ui_messages import UIMessage
from src.handlers.command_services import CommandServices
from src.handlers.conversation_handler import ConversationHandler
from src.services.channel_binding_service import ChannelBindingService
from src.services.localization_service import LocalizationService
from src.services.project_command_service import ProjectCommandQueues, ProjectCommandService
from tests.support.fact_review_world import FakeChannelBindings

_LOC = LocalizationService(FileLocalizationAdapter())
M = UIMessage


def _text(lang: str, message: UIMessage, **fmt: str) -> str:
    template = _LOC.get_ui_string(LanguageCode.from_str(lang), message)
    return template.format(**fmt) if fmt else template


class Commands:
    """A stand-in `$project` service: records each call and answers a fixed reply."""

    def __init__(self, reply: Optional[ProjectReply] = None, fails: bool = False) -> None:
        self.calls: List[Tuple[str, str, str, str, ProjectCommand]] = []
        self.reply = reply or ProjectReply.of(M.PROJECT_ALREADY_BOUND, slug="garden-plan") \
            .then(M.PROJECT_MEMBERS_NONE)
        self.fails = fails

    def usage_fields(self) -> dict:
        return {"types": "`goal`", "modules": "`learning`"}

    async def run(self, user_id: str, platform: str, channel_id: str, channel_type: str,
                  command: ProjectCommand) -> ProjectReply:
        self.calls.append((user_id, platform, channel_id, channel_type, command))
        if self.fails:
            raise RuntimeError("store down")
        return self.reply


def _handler(commands: Any, binding: Any = "default") -> ConversationHandler:
    if binding == "default":
        binding = ChannelBindingService(FakeChannelBindings())
    return ConversationHandler(coordinator=MagicMock(), agent_factory=MagicMock(), localization=_LOC,
                               commands=CommandServices(project_commands=commands), channel_binding_service=binding)


async def _reply(handler: ConversationHandler, command: str, *, platform="slack", channel: Optional[str] = "C0PROJ1",
                 channel_type="channel", lang="en") -> str:
    response = MagicMock()
    response.send_message = AsyncMock()
    metadata = {"platform": platform, "channel_type": channel_type}
    if channel is not None:
        metadata["channel"] = channel
    context = MessageContext(text=f"${command}", session_id=f"u1:{channel}", user_id="u1", account_id="a1",
                             language=lang, attachments=[], metadata=metadata)
    await handler.handle_command(command, context, response)
    assert response.send_message.await_count == 1
    return response.send_message.await_args_list[0].args[0]


async def test_reply_lines_are_rendered_and_joined_in_one_message():
    assert await _reply(_handler(Commands()), "project garden-plan") == (
        _text("en", M.PROJECT_ALREADY_BOUND, slug="garden-plan") + "\n\n" + _text("en", M.PROJECT_MEMBERS_NONE))


@pytest.mark.parametrize("command", ["project", "project off", "project add learning", "project garden-plan goal"])
@pytest.mark.parametrize("platform, binding", [("telegram", "default"), ("slack", None)], ids=["telegram", "no-bindings"])
async def test_every_form_but_list_and_the_reserved_words_needs_slack(command, platform, binding):
    commands = Commands()
    assert await _reply(_handler(commands, binding), command, platform=platform) == _text("en", M.PROJECT_SLACK_ONLY)
    assert commands.calls == []


async def test_list_and_a_reserved_word_reach_the_service_from_telegram():
    commands = Commands()
    handler = _handler(commands, binding=None)
    await _reply(handler, "project list", platform="telegram", channel="777")
    await _reply(handler, "project model", platform="telegram", channel="777")
    assert [(c[1], c[2], c[4].kind) for c in commands.calls] == [
        ("telegram", "777", ProjectCommandKind.LIST), ("telegram", "777", ProjectCommandKind.NOT_YET)]


async def test_a_mention_shaped_context_reaches_the_service_unchanged():
    commands = Commands()
    await _reply(_handler(commands), "project garden-plan goal", channel_type="channel")
    assert commands.calls[0][:4] == ("u1", "slack", "C0PROJ1", "channel")


async def test_without_the_service_the_command_is_unavailable():
    assert await _reply(_handler(None), "project list") == _text("en", M.PROJECT_UNAVAILABLE)


async def test_without_a_channel_id_the_check_fails():
    assert await _reply(_handler(Commands()), "project list", channel=None) == _text("en", M.PROJECT_CHECK_FAILED)


async def test_parse_errors_answer_usage_or_the_slug_rule():
    commands = Commands()
    handler = _handler(commands)
    assert await _reply(handler, "project off now") == _text("en", M.PROJECT_USAGE, types="`goal`",
                                                             modules="`learning`")
    assert await _reply(handler, "project my_proj goal") == _text("en", M.PROJECT_SLUG_INVALID, slug="my_proj")
    assert commands.calls == []


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
def test_the_usage_names_every_typed_command_including_the_save_of_a_draft(lang):
    """A draft's button can fail to arrive or to work; the pasted command is the owner's other way to save it."""
    from src.domain.project_draft_receipt import SAVE_COMMAND
    lines = _text(lang, M.PROJECT_USAGE, types="`goal`", modules="`learning`").split("\n")
    commands = [line.split("`")[1] for line in lines if line.startswith("- `")]
    # The mode word stands in the type position at creation, and `$project mode MODE` sets the mode in force (RFC D19);
    # `$project mode S1 MODE` sets a subproject's, and `$project subprojects` lists every subproject, closed ones too.
    assert commands == ["$project NAME MODE [MODULE ...]", "$project NAME", "$project mode MODE",
                        "$project mode S1 MODE", "$project subprojects", "$project add MODULE",
                        "$project", "$project off", f"{SAVE_COMMAND} CODE"]
    assert len(lines) == 11                    # the heading, the nine commands, the line on changes asked in words


async def test_a_raising_service_answers_failed():
    assert await _reply(_handler(Commands(fails=True)), "project off") == _text("en", M.PROJECT_FAILED)


async def test_a_bind_typed_in_a_dm_is_refused():
    bindings = ChannelBindingService(FakeChannelBindings())
    service = ProjectCommandService(
        store=MagicMock(), sessions=MagicMock(), packages=MagicMock(), bindings=bindings, workspace=MagicMock(),
        workspace_store=MagicMock(), queues=ProjectCommandQueues(), handoff=MagicMock(), notification_state=MagicMock(),
        channel_info=MagicMock(), main_setting=AsyncMock())
    reply = await _reply(_handler(service, bindings), "project garden-plan goal", channel="D0DM1", channel_type="im")
    assert reply == _text("en", M.PROJECT_DM_REFUSED)


FIELDS = {
    "USAGE": {"types": "`area`, `goal`", "modules": "`learning`"}, "SLUG_INVALID": {"slug": "my_proj"},
    "STILL_BOUND": {"slug": "garden-plan"}, "LEFT_UNBOUND": {"slug": "garden-plan"},
    "CHANNEL_TAKEN": {"slug": "garden-plan", "other": "demo-project"},
    "TYPE_REQUIRED": {"slug": "garden-plan", "types": "`goal`"}, "TYPE_UNKNOWN": {"type": "work", "types": "`goal`"},
    "CREATE_REFUSED": {"reason": "modules: no module 'x'"}, "FOLDER_TAKEN": {"slug": "garden-plan"},
    "CREATED": {"slug": "garden-plan", "project": "`garden-plan`", "template": "goal + learning"},
    "BOUND": {"slug": "garden-plan", "project": "`garden-plan`", "template": "goal"},
    "MOVED": {"slug": "garden-plan", "project": "`garden-plan`", "template": "goal", "old_channel": "C0PROJ2"},
    "ALREADY_BOUND": {"slug": "garden-plan"}, "MEMBERS": {"count": "2"},
    "ARGS_IGNORED": {"slug": "garden-plan", "template": "goal"}, "HISTORY_HANDED_OFF": {"count": "4"},
    "STATUS": {"slug": "garden-plan", "project": "`garden-plan`", "template": "goal", "model": "claude · balanced",
               "mode": "Mode: `goal-dispatcher`."},
    "LIST": {"projects": "- `garden-plan`", "types": "`goal`", "modules": "`learning`"},
    "LIST_ITEM": {"slug": "garden-plan", "project": "`garden-plan`", "template": "goal", "channel": "<#C0PROJ1>"},
    "ADD_FOLD_PENDING": {"slug": "garden-plan"}, "ADD_REFUSED": {"reason": "prefix clash"},
    "ADD_FILE_EXISTS": {"path": "review.md"},
    "MODULE_ADDED": {"module": "learning", "slug": "garden-plan", "files": "`review.md`"},
    "UNBOUND": {"slug": "garden-plan"}, "UNBOUND_FOLD_NOT_QUEUED": {"slug": "garden-plan"},
    "TALK_INSTEAD": {"word": "model"},
    "NEW_DRAFT_HERE": {"slug": "garden-plan", "project": "`garden-plan`", "heading": "Brief"},
    "NEW_DRAFT_NO_CHANNEL": {"slug": "garden-plan", "project": "`garden-plan`", "heading": "Standard"},
    "NEW_TYPE_LINE": {"type": "goal", "reason": "it ends"},
    "NEW_MODULES_LINE": {"modules": "learning", "reason": "the work keeps returning to sources"},
    "NEW_MODEL_LINE": {"model": "claude · eco", "cost": "low", "ratio": "x0.5", "reason": "short turns"},
    "BIND_DRAFT": {"slug": "garden-plan", "project": "`garden-plan`", "reason": "this channel is for the garden"},
    "CREATED_NO_CHANNEL": {"slug": "garden-plan", "project": "`garden-plan`", "template": "goal"},
    "PROPOSAL_EXISTS": {"slug": "garden-plan"},
    "PROPOSAL_NO_PROJECT": {"slug": "garden-plan"}, "PROPOSAL_CHANGED": {"reason": "the tier is not offered"},
    "ATTACH_DRAFT": {"slug": "garden-plan", "module": "learning", "reason": "you keep repeating the same mistakes"},
    "DETACH_DRAFT": {"slug": "garden-plan", "module": "learning", "files": "`review.md`, `mistakes.md`",
                     "sections": "Recurring mistakes", "reason": "you stopped reviewing"},
    "MODEL_DRAFT": {"slug": "garden-plan", "current": "claude · balanced", "model": "openai · eco", "cost": "low",
                    "ratio": "x0.05", "reason": "short notes", "trade_off": "shallower answers"},
    "UNBIND_DRAFT": {"slug": "garden-plan", "reason": "the work moved"},
    "MODULE_REMOVED": {"slug": "garden-plan", "module": "learning"},
    "MODEL_SWITCHED": {"slug": "garden-plan", "model": "openai · eco"},
    "MODEL_SWITCHED_FRESH": {"slug": "garden-plan", "model": "openai · eco"}, "MODEL_FROM_NOW": {"model": "openai · eco"},
    "PROPOSAL_MODULES_CHANGED": {"slug": "garden-plan"}, "PROPOSAL_MODEL_CHANGED": {"slug": "garden-plan"},
    "PROPOSAL_NOT_HERE": {"slug": "garden-plan"}, "CHANGE_FOLD_PENDING": {"slug": "garden-plan"},
    "ADD_FILE_UNREADABLE": {"path": "mistakes.md", "reason": "line 1 does not parse"},
    "MODEL_NOT_SWITCHED": {"slug": "garden-plan", "model": "openai · eco"},
    "MODEL_SWITCHED_NOT_FRESH": {"slug": "garden-plan", "model": "openai · eco"}, "RATIO_CLAUSE": {"ratio": "x0.05"},
    "TEXT_DRAFT_TURN": {"slug": "garden-plan", "part": "section Brief"},
    "TEXT_DRAFT_FOLD": {"slug": "garden-plan", "part": "section Brief"},
    "TEXT_REASON_LINE": {"reason": "the goal moved to spring"}, "TEXT_PART_BRIEF": {"heading": "Brief"},
    "TEXT_SAVED": {"slug": "garden-plan", "part": "rules (rules.md)"},
    "TEXT_STALE": {"slug": "garden-plan", "part": "section Brief"}, "TEXT_NO_PROJECT": {"slug": "garden-plan"},
    "LIST_ARCHIVED": {"projects": "- `garden-plan`"},
    "LIST_ARCHIVED_ITEM": {"slug": "garden-plan", "project": "`garden-plan`", "template": "goal", "date": "2026-11-30",
                           "outcome": "reached"},
    "CLOSE_DRAFT": {"slug": "garden-plan", "project": "`garden-plan`", "outcome": "reached", "reason": "you said the beds are planted"},
    "CLOSED": {"slug": "garden-plan", "project": "`garden-plan`", "outcome": "reached"},
    "CLOSED_FOLD_NOT_QUEUED": {"slug": "garden-plan", "project": "`garden-plan`", "outcome": "dropped"},
    "IS_ARCHIVED": {"slug": "garden-plan"}, "PROPOSAL_ARCHIVED": {"slug": "garden-plan"},
    "REOPEN_DRAFT": {"slug": "garden-plan", "project": "`garden-plan`", "reason": "you said this channel is for the garden again"},
    "REOPENED": {"slug": "garden-plan", "project": "`garden-plan`"},
    "REOPEN_REFUSED": {"slug": "garden-plan", "reason": "coaching-demo is a coaching type whose programme is not registered"},
    "CLOSED_REMINDERS": {"slug": "garden-plan", "reminders": "- water the seedlings: 2026-12-03 08:00, once"},
    "CLOSED_REMINDER_ONCE": {"text": "water the seedlings", "when": "2026-12-03 08:00"},
    "CLOSED_REMINDER_REPEATS": {"text": "check the frost cover", "when": "2026-12-04 07:00", "recurrence": "daily"},
    # A project's names (ENGINEERING.md § 8 "Names"): the rename notice and answer, a new project's aliases line, and
    # the description line of the new-project and rename notices and of the rename's answer.
    "RENAME_DRAFT": {"slug": "garden-plan", "project": "Garden plan (`garden-plan`)", "title": "Spring garden",
                     "aliases": "beds, veg patch", "reason": "you call it the spring garden"},
    "RENAMED": {"slug": "garden-plan", "title": "Spring garden", "aliases": "beds, veg patch"},
    "NEW_ALIASES_LINE": {"aliases": "beds, veg patch"},
    "DESCRIPTION_LINE": {"description": "raised beds for herbs, planted by May"},
    # `$project help`: the line that links the guide's projects section on its page.
    "HELP_GUIDE": {"url": "https://bot.example.test/cabinet/help/guide?lang=en#projects"},
    # `$project status`: the spend line (design S6, ENGINEERING.md "Spend").
    "SPEND": {"week": "$2.50", "total": "$3.50", "since": "2026-12-01", "turns": "$2.00", "keepalive": "$0.50",
              "folds": "$1.00"},
    # The same line in a project whose plans were checked: four kinds that add up to the total.
    "SPEND_CHECKS": {"week": "$2.50", "total": "$3.75", "since": "2026-12-01", "turns": "$2.00", "keepalive": "$0.50",
                     "folds": "$1.00", "checks": "$0.25"},
    # The same in a project whose finished sittings were read, without a plan check and with one.
    "SPEND_READS": {"week": "$2.50", "total": "$4.25", "since": "2026-12-01", "turns": "$2.00", "keepalive": "$0.50",
                    "folds": "$1.00", "reads": "$0.75"},
    "SPEND_CHECKS_READS": {"week": "$2.50", "total": "$4.50", "since": "2026-12-01", "turns": "$2.00",
                           "keepalive": "$0.50", "folds": "$1.00", "checks": "$0.25", "reads": "$0.75"},
    # `$project status`: the line that new items wait in the inbox (PROJECT_INBOX_RFC A1, §4.6 "Waiting items").
    "INBOX_WAITING": {"count": "3"},
    # A project's mode (RFC D19): the refusal of a creation without a mode, the new-project notice's mode line, the
    # mode proposal (a change, and a first mode for a project without one), the save's answers, and the status's mode
    # sentence (set / none yet with the type's modes).
    "MODE_REQUIRED": {"type": "goal", "slug": "garden-plan", "modes": "`goal-dispatcher`, `goal-mapping`"},
    "NEW_MODE_LINE": {"mode": "goal-dispatcher", "reason": "the result can be checked"},
    "MODE_DRAFT": {"project": "`garden-plan`", "mode": "goal-engineer", "current": "goal-dispatcher",
                   "reason": "the way to the result is not clear any more"},
    "MODE_DRAFT_FIRST": {"project": "`garden-plan`", "mode": "goal-mapping", "reason": "neither is clear yet"},
    "MODE_SET": {"project": "`garden-plan`", "mode": "goal-engineer"},
    "MODE_REFUSED": {"reason": "area-topic is a mode of an area, not of a goal"},
    "MODE_UNCHANGED": {"project": "`garden-plan`", "mode": "goal-engineer"},
    "STATUS_MODE": {"mode": "goal-engineer"},
    "STATUS_NO_MODE": {"modes": "`goal-dispatcher`, `goal-mapping`"},
    # A change of subprojects (draft kinds `subproject`, `restructure`, `close_subproject`): the notice's header and
    # footer, its lines per child opened, closed, item moved and item that stays, and the save's answer with the tree.
    "STRUCTURE_DRAFT": {"project": "Home at 12 Oak Street (`oak-street`)", "reason": "the shed is a goal of its own",
                        "button": "Open subproject"},
    "STRUCTURE_OPEN_LINE": {"id": "S1", "title": "Garden shed", "kind": "goal, goal-dispatcher",
                            "reason": " — the shed is clear and so is the way to it"},
    "STRUCTURE_PURPOSE_LINE": {"purpose": "A dry garden shed, felt 10 m2"},
    "STRUCTURE_BRIEF_LINE": {"brief": "Purpose: a dry shed. Done when: the roof is on."},
    "STRUCTURE_CLOSE_LINE": {"id": "S1", "outcome": "reached", "done": "The roof is on.", "result": "A dry shed.",
                             "ending": "Finished before the frost."},
    "STRUCTURE_MOVE_LINE": {"line": "T3 · Shed roof · topics/shed-roof.md", "target": "S1"},
    "STRUCTURE_STAY_LINE": {"line": "RC1", "reason": "recurring checks have no place in a goal"},
    "STRUCTURE_SAVED": {"project": "Home at 12 Oak Street (`oak-street`)",
                        "tree": "S1 · Garden shed — goal, goal-dispatcher"},
    # A subproject's own changes and listings: `$project mode S1 MODE`, `$project subprojects`, the status's tree, and
    # the drafts of a part's mode and names with the save's answers.
    "SUBPROJECT_MODE_SET": {"subproject": "S1", "project": "Home at 12 Oak Street (`oak-street`)",
                            "mode": "goal-engineer"},
    "SUBPROJECT_MODE_UNCHANGED": {"subproject": "S1", "project": "Home at 12 Oak Street (`oak-street`)",
                                  "mode": "goal-engineer"},
    "SUBPROJECT_UNKNOWN": {"subproject": "S4", "project": "Home at 12 Oak Street (`oak-street`)"},
    "SUBPROJECT_RENAMED": {"subproject": "S1", "project": "Home at 12 Oak Street (`oak-street`)",
                           "title": "Tool shed", "aliases": "shed"},
    "STATUS_SUBPROJECTS": {"parts": "S1 · Garden shed — goal, goal-dispatcher — A dry garden shed, felt 10 m2"},
    "SUBPROJECT_LINE": {"id": "S1", "title": "Garden shed", "kind": "goal, goal-dispatcher",
                        "purpose": "A dry garden shed, felt 10 m2"},
    "SUBPROJECTS_NONE": {"project": "Home at 12 Oak Street (`oak-street`)"},
    "SUBPROJECTS_OPEN": {"project": "Home at 12 Oak Street (`oak-street`)",
                         "parts": "S1 · Garden shed — goal, goal-dispatcher — A dry garden shed, felt 10 m2"},
    "SUBPROJECTS_NO_OPEN": {"project": "Home at 12 Oak Street (`oak-street`)"},
    "SUBPROJECTS_CLOSED": {"parts": "S3 · Rain tank — goal, goal-dispatcher — closed 2027-04-02 as `reached`"},
    "SUBPROJECT_CLOSED_LINE": {"id": "S3", "title": "Rain tank", "kind": "goal, goal-dispatcher", "date": "2027-04-02",
                               "outcome": "reached", "done": "The tank is set on its base.",
                               "result": "Rain water for the beds.", "ending": "Reached when the tap was fitted."},
    "SUBPROJECT_MODE_DRAFT": {"subproject": "S1", "project": "Home at 12 Oak Street (`oak-street`)",
                              "mode": "goal-engineer", "current": "goal-dispatcher",
                              "reason": "the way to the roof is not known any more"},
    "SUBPROJECT_RENAME_DRAFT": {"subproject": "S1", "project": "Home at 12 Oak Street (`oak-street`)",
                                "title": "Tool shed", "aliases": "shed", "reason": "you call it the tool shed now"},
    # What waits for the next fold (the press writes the record, the fold the files): a part's Brief before its file is
    # written and an item to move into it, under the part's line of `$project subprojects`.
    "SUBPROJECT_BRIEF_AT_FOLD": {"id": "S1", "brief": "Purpose: a dry shed. Done when: the roof is on."},
    "SUBPROJECT_MOVE_AT_FOLD": {"line": "T3 · Shed roof · topics/shed-roof.md", "source": "the project"},
}
NEW_KEYS = [m for m in UIMessage if m.name.startswith("PROJECT_") and not m.name.startswith("PROJECT_FOLD_")
            and m is not M.PROJECT_CHANNEL_BINDING_LOCKED]


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
@pytest.mark.parametrize("message", NEW_KEYS, ids=[m.name for m in NEW_KEYS])
def test_every_project_text_formats_with_its_documented_fields(lang, message):
    text = _text(lang, message, **FIELDS.get(message.name[len("PROJECT_"):], {}))
    assert text and "{" not in text and "}" not in text


PROJECT_DRAFT_KEYS = [
    M.PROJECT_TEXT_DRAFT_TURN, M.PROJECT_TEXT_DRAFT_FOLD, M.PROJECT_TEXT_REASON_LINE, M.PROJECT_TEXT_PART_BRIEF,
    M.PROJECT_TEXT_PART_RULES, M.PROJECT_DRAFT_SAVE_BUTTON, M.PROJECT_TEXT_SAVED,
    M.PROJECT_DRAFT_NOT_FOUND, M.PROJECT_TEXT_STALE, M.PROJECT_TEXT_NO_PROJECT, M.PROJECT_DRAFT_REJECTED,
    M.PROJECT_DRAFT_UNAVAILABLE, M.PROJECT_DRAFT_DELIVERY_FAILED, M.PROJECT_DRAFT_FILE_FALLBACK,
]


PROJECT_PROPOSAL_KEY_NAMES = {
    "PROJECT_TALK_INSTEAD", "PROJECT_NEW_DRAFT_HERE", "PROJECT_NEW_DRAFT_NO_CHANNEL", "PROJECT_NEW_TYPE_LINE",
    "PROJECT_NEW_MODULES_LINE", "PROJECT_NEW_MODULES_NONE", "PROJECT_NEW_MODEL_LINE", "PROJECT_COST_LOW",
    "PROJECT_COST_MEDIUM", "PROJECT_COST_HIGH", "PROJECT_COST_VERY_HIGH", "PROJECT_COST_UNKNOWN", "PROJECT_BIND_DRAFT",
    "PROJECT_CREATE_HERE_BUTTON", "PROJECT_CREATE_NO_CHANNEL_BUTTON", "PROJECT_BIND_HERE_BUTTON",
    "PROJECT_CREATED_NO_CHANNEL", "PROJECT_PROPOSAL_STALE", "PROJECT_PROPOSAL_EXISTS", "PROJECT_PROPOSAL_NO_PROJECT",
    "PROJECT_PROPOSAL_CHANGED",
}
# S2-S5 of the same design: the notices, buttons and save answers of a project's changes (attach, detach, model,
# unbind), the line after a model switch, and the refusals of a stale change and of a re-attach file that does not read.
PROJECT_CHANGE_KEY_NAMES = {
    "PROJECT_ATTACH_DRAFT", "PROJECT_DETACH_DRAFT", "PROJECT_MODEL_DRAFT", "PROJECT_MODEL_FRESH_LINE",
    "PROJECT_UNBIND_DRAFT", "PROJECT_ATTACH_BUTTON", "PROJECT_DETACH_BUTTON", "PROJECT_SWITCH_BUTTON",
    "PROJECT_SWITCH_FRESH_BUTTON", "PROJECT_UNBIND_BUTTON", "PROJECT_MODULE_REMOVED", "PROJECT_MODEL_SWITCHED",
    "PROJECT_MODEL_SWITCHED_FRESH", "PROJECT_PROPOSAL_MODULES_CHANGED",
    "PROJECT_PROPOSAL_MODEL_CHANGED", "PROJECT_PROPOSAL_NOT_HERE", "PROJECT_CHANGE_FOLD_PENDING",
    "PROJECT_ADD_FILE_UNREADABLE",
    # The fresh-start fix (a0b170d70) and the text review (1bba71518): a fresh switch whose fold failed, a fresh
    # switch applied at once when no fold could be queued, and the price-ratio clause left out when unknown.
    "PROJECT_MODEL_NOT_SWITCHED", "PROJECT_MODEL_SWITCHED_NOT_FRESH", "PROJECT_RATIO_CLAUSE",
}
# A project's close and reopen (ENGINEERING.md § 9, RFC §5.6): the close notice, its button and the save's answers, the
# refusals of a closed project, the reopen notice, its button and answer, the reopen's refusal of a coaching type whose
# programme is not registered (COACHING_PLATFORM_RFC §5.7), the closed projects of `$project list`, and the closed
# project's open reminders listed in the primary chat.
PROJECT_CLOSE_KEY_NAMES = {
    "PROJECT_LIST_ARCHIVED", "PROJECT_LIST_ARCHIVED_ITEM", "PROJECT_CLOSE_DRAFT", "PROJECT_CLOSE_BUTTON",
    "PROJECT_CLOSED", "PROJECT_CLOSED_FOLD_NOT_QUEUED", "PROJECT_IS_ARCHIVED", "PROJECT_PROPOSAL_ARCHIVED",
    "PROJECT_REOPEN_DRAFT", "PROJECT_REOPEN_BUTTON", "PROJECT_REOPENED", "PROJECT_CLOSED_REMINDERS",
    "PROJECT_CLOSED_REMINDER_ONCE", "PROJECT_CLOSED_REMINDER_REPEATS", "PROJECT_REOPEN_REFUSED",
}
# A project's names (ENGINEERING.md § 8 "Names"): the rename notice, its button and its answer, the aliases line of
# a new-project notice, and the description line of the new-project and rename notices and of the rename's answer.
PROJECT_NAME_KEY_NAMES = {
    "PROJECT_RENAME_DRAFT", "PROJECT_RENAME_BUTTON", "PROJECT_RENAMED", "PROJECT_NEW_ALIASES_LINE",
    "PROJECT_DESCRIPTION_LINE",
}
# `$project help`: the line after the usage that links the guide's projects section, and its variant naming `$guide`
# when no guide page is wired.
PROJECT_HELP_KEY_NAMES = {"PROJECT_HELP_GUIDE", "PROJECT_HELP_GUIDE_FILE"}
# `$project status`'s spend line (design S6): the last 7 days, the total and its kinds, the same with the plan checks of
# a project that paid for one (COACHING_PLATFORM_RFC §5.3.6), with the readings of its sittings, with both, or that
# nothing is counted yet.
PROJECT_SPEND_KEY_NAMES = {"PROJECT_SPEND", "PROJECT_SPEND_CHECKS", "PROJECT_SPEND_READS", "PROJECT_SPEND_CHECKS_READS",
                           "PROJECT_SPEND_NONE"}
# `$project status`'s inbox line (PROJECT_INBOX_RFC A1): new items wait, with their count.
PROJECT_INBOX_KEY_NAMES = {"PROJECT_INBOX_WAITING"}
# A project's mode (RFC D19): the creation refusal without a mode, the new-project notice's mode line, the mode
# proposal (a change, and a first mode), its button, the save's answers, and the status's mode sentence.
PROJECT_MODE_KEY_NAMES = {
    "PROJECT_MODE_REQUIRED", "PROJECT_NEW_MODE_LINE", "PROJECT_MODE_DRAFT", "PROJECT_MODE_DRAFT_FIRST",
    "PROJECT_MODE_BUTTON", "PROJECT_MODE_SET", "PROJECT_MODE_REFUSED", "PROJECT_MODE_UNCHANGED",
    "PROJECT_STATUS_MODE", "PROJECT_STATUS_NO_MODE",
}
# A change of subprojects (draft kinds `subproject`, `restructure`, `close_subproject`): the notice's header, its line
# per child opened (with its purpose and Brief), closed, item moved and item that stays, the name of the project as a
# move's target, the save's answer with the tree after it (or none open), and the three buttons.
PROJECT_STRUCTURE_KEY_NAMES = {
    "PROJECT_STRUCTURE_DRAFT", "PROJECT_STRUCTURE_OPEN_LINE", "PROJECT_STRUCTURE_PURPOSE_LINE",
    "PROJECT_STRUCTURE_BRIEF_LINE", "PROJECT_STRUCTURE_CLOSE_LINE", "PROJECT_STRUCTURE_MOVE_LINE",
    "PROJECT_STRUCTURE_STAY_LINE", "PROJECT_STRUCTURE_THE_PROJECT", "PROJECT_STRUCTURE_SAVED",
    "PROJECT_STRUCTURE_TREE_EMPTY", "PROJECT_SUBPROJECT_BUTTON", "PROJECT_RESTRUCTURE_BUTTON",
    "PROJECT_CLOSE_SUBPROJECT_BUTTON",
}
# A subproject's own changes and listings: `$project mode S1 MODE` (set, unchanged, no such open part), the rename's
# answer, the status's tree and its line, `$project subprojects` (none, open, none open, closed and the closed line), and
# the drafts of a part's mode and names.
PROJECT_SUBPROJECT_KEY_NAMES = {
    "PROJECT_SUBPROJECT_MODE_SET", "PROJECT_SUBPROJECT_MODE_UNCHANGED", "PROJECT_SUBPROJECT_UNKNOWN",
    "PROJECT_SUBPROJECT_RENAMED", "PROJECT_STATUS_SUBPROJECTS", "PROJECT_SUBPROJECT_LINE", "PROJECT_SUBPROJECTS_NONE",
    "PROJECT_SUBPROJECTS_OPEN", "PROJECT_SUBPROJECTS_NO_OPEN", "PROJECT_SUBPROJECTS_CLOSED",
    "PROJECT_SUBPROJECT_CLOSED_LINE", "PROJECT_SUBPROJECT_MODE_DRAFT", "PROJECT_SUBPROJECT_RENAME_DRAFT",
}
# The owner's press writes the record only and the next fold moves the items and writes a new part's file (alek-ops
# design project_subprojects_cards.md, delta 2026-12-07): the save's line that the items move at the next fold, and
# under a part's line of `$project subprojects` its Brief before its file is written and each item to move into it.
PROJECT_AT_FOLD_KEY_NAMES = {
    "PROJECT_STRUCTURE_MOVES_AT_FOLD", "PROJECT_SUBPROJECT_BRIEF_AT_FOLD", "PROJECT_SUBPROJECT_MOVE_AT_FOLD",
}

# The three keys of a project whose type is led by a programme or has a model of its own (COACHING_PLATFORM_RFC §5.7):
# the receipt's sentence that the acquaintance begins here or in the channel to come, and the model line's reason when
# code put the proposal on the type's own model.
PROJECT_PROGRAMME_KEY_NAMES = {
    "PROJECT_PROGRAMME_BEGINS_HERE", "PROJECT_PROGRAMME_BEGINS_THERE", "PROJECT_NEW_MODEL_TYPE_REASON",
}


def test_the_new_keys_are_the_documented_ones():
    # 82 = the 62 below, less PROJECT_NOT_AVAILABLE_YET (replaced by PROJECT_TALK_INSTEAD: `$project model|brief|rules`
    # now tell the owner to say what he wants, alek-ops design project_conversational_management.md), plus the 21 keys of
    # the projects specialist's proposals, pinned by name; 101 = those 82 plus the 19 keys of a project's changes
    # (S2-S5) and the 3 of the fresh-start fix and the ratio clause: 104, the 22 change keys pinned by name; 118 = those
    # 104 plus the 14 keys of a project's close and reopen, pinned by name; 119 = those 118 plus
    # PROJECT_DRAFT_FILE_FALLBACK (a draft whose file did not upload gets its text inline, fix 42c966fcf), pinned with
    # the draft keys; 123 = those 119 plus the 4 keys of a project's names, pinned by name; 125 = those 123 plus the 2
    # keys of `$project help`, pinned by name; 127 = those 125 plus the 2 keys of the status's spend line, pinned by name;
    # 128 = those 127 plus PROJECT_DESCRIPTION_LINE (a project's one-sentence description), pinned with the names keys;
    # 129 = those 128 plus the status's inbox line (PROJECT_INBOX_RFC A1), pinned by name; 128 = those 129 less
    # PROJECT_TEXT_SAVED_NEXT_FOLD (a Brief save no longer touches the generation's snapshot, so no save waits for a
    # fold: decisions/project_prefix_frozen_per_generation.md, owner rule 2026-12-04); 138 = those 128 plus the 10 keys
    # of a project's mode (RFC D19), pinned by name; 164 = those 138 plus the 13 keys of a change of subprojects and the
    # 13 of a subproject's own changes and listings, each pinned by name; 167 = those 164 plus the 3 keys of what waits
    # for the next fold (the press writes the record only, delta 2026-12-07), pinned by name; 166 = those 167 less
    # PROJECT_MODEL_FROM_NOW (the model line is no longer posted: decisions/chat_carries_conversation_only.md); 167 =
    # those 166 plus PROJECT_REOPEN_REFUSED (a coaching type refused at reopen while its programme is not registered,
    # COACHING_PLATFORM_RFC §5.7), pinned with the close keys; 168 = those 167 plus PROJECT_SPEND_CHECKS (the spend line
    # of a project whose plans were checked), pinned with the spend keys; 171 = those 168 plus the 3 keys of a project
    # led by a programme, pinned by name; 173 = those 171 plus PROJECT_SPEND_READS and PROJECT_SPEND_CHECKS_READS (the
    # spend line of a project whose sittings were read), pinned with the spend keys.
    assert len(NEW_KEYS) == 173
    assert "PROJECT_NOT_AVAILABLE_YET" not in UIMessage.__members__
    assert "PROJECT_TEXT_SAVED_NEXT_FOLD" not in UIMessage.__members__
    new_names = {m.name for m in NEW_KEYS}
    assert len(PROJECT_PROPOSAL_KEY_NAMES) == 21 and PROJECT_PROPOSAL_KEY_NAMES <= new_names
    assert len(PROJECT_CHANGE_KEY_NAMES) == 21 and PROJECT_CHANGE_KEY_NAMES <= new_names
    assert len(PROJECT_CLOSE_KEY_NAMES) == 15 and PROJECT_CLOSE_KEY_NAMES <= new_names
    assert len(PROJECT_NAME_KEY_NAMES) == 5 and PROJECT_NAME_KEY_NAMES <= new_names
    assert len(PROJECT_HELP_KEY_NAMES) == 2 and PROJECT_HELP_KEY_NAMES <= new_names
    assert len(PROJECT_SPEND_KEY_NAMES) == 5 and PROJECT_SPEND_KEY_NAMES <= new_names
    assert len(PROJECT_INBOX_KEY_NAMES) == 1 and PROJECT_INBOX_KEY_NAMES <= new_names
    assert len(PROJECT_MODE_KEY_NAMES) == 10 and PROJECT_MODE_KEY_NAMES <= new_names
    assert len(PROJECT_STRUCTURE_KEY_NAMES) == 13 and PROJECT_STRUCTURE_KEY_NAMES <= new_names
    assert len(PROJECT_SUBPROJECT_KEY_NAMES) == 13 and PROJECT_SUBPROJECT_KEY_NAMES <= new_names
    assert not PROJECT_CHANGE_KEY_NAMES & PROJECT_PROPOSAL_KEY_NAMES
    assert not PROJECT_CLOSE_KEY_NAMES & (PROJECT_PROPOSAL_KEY_NAMES | PROJECT_CHANGE_KEY_NAMES)
    assert not PROJECT_NAME_KEY_NAMES & (PROJECT_PROPOSAL_KEY_NAMES | PROJECT_CHANGE_KEY_NAMES | PROJECT_CLOSE_KEY_NAMES)
    assert not PROJECT_HELP_KEY_NAMES & (PROJECT_PROPOSAL_KEY_NAMES | PROJECT_CHANGE_KEY_NAMES | PROJECT_CLOSE_KEY_NAMES
                                         | PROJECT_NAME_KEY_NAMES)
    assert not PROJECT_SPEND_KEY_NAMES & (PROJECT_PROPOSAL_KEY_NAMES | PROJECT_CHANGE_KEY_NAMES
                                          | PROJECT_CLOSE_KEY_NAMES | PROJECT_NAME_KEY_NAMES | PROJECT_HELP_KEY_NAMES)
    assert not PROJECT_INBOX_KEY_NAMES & (PROJECT_PROPOSAL_KEY_NAMES | PROJECT_CHANGE_KEY_NAMES | PROJECT_CLOSE_KEY_NAMES
                                          | PROJECT_NAME_KEY_NAMES | PROJECT_HELP_KEY_NAMES | PROJECT_SPEND_KEY_NAMES)
    assert not PROJECT_MODE_KEY_NAMES & (PROJECT_PROPOSAL_KEY_NAMES | PROJECT_CHANGE_KEY_NAMES | PROJECT_CLOSE_KEY_NAMES
                                         | PROJECT_NAME_KEY_NAMES | PROJECT_HELP_KEY_NAMES | PROJECT_SPEND_KEY_NAMES
                                         | PROJECT_INBOX_KEY_NAMES)
    earlier = (PROJECT_PROPOSAL_KEY_NAMES | PROJECT_CHANGE_KEY_NAMES | PROJECT_CLOSE_KEY_NAMES | PROJECT_NAME_KEY_NAMES
               | PROJECT_HELP_KEY_NAMES | PROJECT_SPEND_KEY_NAMES | PROJECT_INBOX_KEY_NAMES | PROJECT_MODE_KEY_NAMES)
    assert not PROJECT_STRUCTURE_KEY_NAMES & earlier
    assert not PROJECT_SUBPROJECT_KEY_NAMES & (earlier | PROJECT_STRUCTURE_KEY_NAMES)
    assert len(PROJECT_AT_FOLD_KEY_NAMES) == 3 and PROJECT_AT_FOLD_KEY_NAMES <= new_names
    assert not PROJECT_AT_FOLD_KEY_NAMES & (earlier | PROJECT_STRUCTURE_KEY_NAMES | PROJECT_SUBPROJECT_KEY_NAMES)
    assert len(PROJECT_PROGRAMME_KEY_NAMES) == 3 and PROJECT_PROGRAMME_KEY_NAMES <= new_names
    assert not PROJECT_PROGRAMME_KEY_NAMES & (earlier | PROJECT_STRUCTURE_KEY_NAMES | PROJECT_SUBPROJECT_KEY_NAMES
                                              | PROJECT_AT_FOLD_KEY_NAMES)
    assert len(new_names - PROJECT_PROPOSAL_KEY_NAMES - PROJECT_CHANGE_KEY_NAMES - PROJECT_CLOSE_KEY_NAMES
               - PROJECT_NAME_KEY_NAMES - PROJECT_HELP_KEY_NAMES - PROJECT_SPEND_KEY_NAMES - PROJECT_INBOX_KEY_NAMES
               - PROJECT_MODE_KEY_NAMES - PROJECT_STRUCTURE_KEY_NAMES - PROJECT_SUBPROJECT_KEY_NAMES
               - PROJECT_AT_FOLD_KEY_NAMES - PROJECT_PROGRAMME_KEY_NAMES) == 61
    # The 48th: the notice of an owner turn whose project record could not be read (no model runs). Each locale has its
    # own text, read from the locale module itself so a fallback to English cannot stand in for a missing one.
    from src.locales import en, es, fr, uk
    assert M.PROJECT_SETTINGS_UNREADABLE in NEW_KEYS
    texts = [mod.UI_STRINGS[M.PROJECT_SETTINGS_UNREADABLE.value] for mod in (en, uk, fr, es)]
    assert all(texts) and len(set(texts)) == 4
    # The 49th to the 61st: a project draft's notice, its Save button and every outcome of the save (decision
    # project_owner_texts_by_draft.md), plus the line before a draft's text sent inline when its file did not upload,
    # each present in every locale module itself; PROJECT_TEXT_SAVED_NEXT_FOLD is gone with the outcome it answered.
    assert all(key in NEW_KEYS for key in PROJECT_DRAFT_KEYS) and len(set(PROJECT_DRAFT_KEYS)) == 14
    assert all(mod.UI_STRINGS.get(key.value) for key in PROJECT_DRAFT_KEYS for mod in (en, uk, fr, es))
    # The 21 proposal keys: each present in every locale module itself, and each in the per-locale format check below.
    assert all(mod.UI_STRINGS.get(UIMessage[name].value) for name in PROJECT_PROPOSAL_KEY_NAMES
               for mod in (en, uk, fr, es))
    assert {m.name for m in PROPOSAL_KEYS} == PROJECT_PROPOSAL_KEY_NAMES
    # The 22 change keys, the 15 close keys, the 4 name keys, the 2 help keys, the 5 spend keys, the inbox key and the
    # 10 mode keys, the 3 keys of what waits for the next fold and the 3 of a project led by a programme: each present
    # in every locale module itself, and each formats there with its documented fields (FIELDS) leaving no placeholder.
    for name in sorted(PROJECT_CHANGE_KEY_NAMES | PROJECT_CLOSE_KEY_NAMES | PROJECT_NAME_KEY_NAMES
                       | PROJECT_HELP_KEY_NAMES | PROJECT_SPEND_KEY_NAMES | PROJECT_INBOX_KEY_NAMES
                       | PROJECT_MODE_KEY_NAMES | PROJECT_AT_FOLD_KEY_NAMES | PROJECT_PROGRAMME_KEY_NAMES):
        for mod in (en, uk, fr, es):
            raw = mod.UI_STRINGS.get(UIMessage[name].value)
            assert raw, (name, mod.__name__)
            text = raw.format(**FIELDS.get(name[len("PROJECT_"):], {}))
            assert text and "{" not in text and "}" not in text, (name, mod.__name__)
    # A spend line shows every amount it is given, in each language: a kind left out would not add up to the total.
    for name in ("PROJECT_SPEND", "PROJECT_SPEND_CHECKS", "PROJECT_SPEND_READS", "PROJECT_SPEND_CHECKS_READS"):
        fields = FIELDS[name[len("PROJECT_"):]]
        for mod in (en, uk, fr, es):
            raw = mod.UI_STRINGS[UIMessage[name].value]
            assert all(f"{{{field}}}" in raw for field in fields), (name, mod.__name__)


# --- `$project save CODE` (decision project_owner_texts_by_draft.md) ----------------------------------------------------

class Drafts:
    """A stand-in ProjectDraftService: records each save and answers a scripted outcome or raises."""

    def __init__(self, outcome: Any) -> None:
        self.saves: List[Tuple[str, str]] = []
        self.outcome = outcome

    async def save(self, user_id: str, code: str) -> Any:
        self.saves.append((user_id, code))
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def _drafts_handler(drafts: Any) -> ConversationHandler:
    return ConversationHandler(coordinator=MagicMock(), agent_factory=MagicMock(), localization=_LOC,
                               commands=CommandServices(project_commands=Commands(), project_drafts=drafts),
                               channel_binding_service=None)


def _draft(kind: str = "brief") -> Any:
    from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind
    from src.domain.project_owner_text import OwnerTextPayload
    return ProjectDraft(user_id="u1", slug="garden-plan", kind=ProjectDraftKind(kind), reason="y",
                        origin=DraftOrigin.MODEL, generation=1, payload=OwnerTextPayload(text="x", base="0",
                                                                                         heading="Brief"))


async def test_save_answers_what_the_save_came_to_from_any_platform():
    from src.domain.exceptions import ProjectDraftRefused
    from src.domain.project_draft import ProjectDraftSaved, SaveOutcome, SaveRefusal
    brief = _text("en", M.PROJECT_TEXT_PART_BRIEF, heading="Brief")
    saved = Drafts(ProjectDraftSaved(outcome=SaveOutcome.SAVED, draft=_draft()))
    assert await _reply(_drafts_handler(saved), "project save ab12", platform="telegram", channel="777") == _text(
        "en", M.PROJECT_TEXT_SAVED, slug="garden-plan", part=brief)
    assert saved.saves == [("u1", "ab12")]
    stale = Drafts(ProjectDraftRefused(SaveRefusal.STALE, _draft()))
    assert await _reply(_drafts_handler(stale), "project save ab12") == _text(
        "en", M.PROJECT_TEXT_STALE, slug="garden-plan", part=brief)
    missing = Drafts(ProjectDraftRefused(SaveRefusal.NOT_FOUND))
    assert await _reply(_drafts_handler(missing), "project save zz99") == _text("en", M.PROJECT_DRAFT_NOT_FOUND)


async def test_a_failing_save_answers_unavailable_and_without_the_service_the_command_is_unavailable():
    assert await _reply(_drafts_handler(Drafts(RuntimeError("store down"))), "project save ab12") == _text(
        "en", M.PROJECT_DRAFT_UNAVAILABLE)
    assert await _reply(_drafts_handler(None), "project save ab12") == _text("en", M.PROJECT_UNAVAILABLE)


TEXT_FIELDS = {"slug": "garden-plan", "part": "section Brief", "heading": "Brief", "reason": "you set the purpose"}
TEXT_KEYS = [m for m in UIMessage if m.name.startswith(("PROJECT_TEXT_", "PROJECT_DRAFT_"))] + [
    M.PROJECT_FOLD_WARN_DRAFT_DROPPED]


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
@pytest.mark.parametrize("message", TEXT_KEYS, ids=[m.name for m in TEXT_KEYS])
def test_every_project_text_draft_string_formats_with_its_fields_in_every_language(lang, message):
    from src.locales import en, es, fr, uk
    module = {"en": en, "uk": uk, "fr": fr, "es": es}[lang]
    raw = module.UI_STRINGS[message.value]
    text = raw.format(**TEXT_FIELDS)
    assert text and "{" not in text and "}" not in text


# --- the projects specialist's proposals and `$project model|brief|rules` (design project_conversational_management.md)

PROPOSAL_FIELDS = {
    "TALK_INSTEAD": {"word": "model"},
    "NEW_DRAFT_HERE": {"slug": "herb-bed", "project": "`herb-bed`", "heading": "Brief"},
    "NEW_DRAFT_NO_CHANNEL": {"slug": "herb-bed", "project": "`herb-bed`", "heading": "Standard"},
    "NEW_TYPE_LINE": {"type": "goal", "reason": "it ends"}, "NEW_MODULES_LINE": {"modules": "learning", "reason": "r"},
    "NEW_MODEL_LINE": {"model": "claude · eco", "cost": "low", "ratio": "x0.5", "reason": "r"},
    "BIND_DRAFT": {"slug": "herb-bed", "project": "`herb-bed`", "reason": "r"},
    "CREATED_NO_CHANNEL": {"slug": "herb-bed", "project": "`herb-bed`", "template": "goal"},
    "PROPOSAL_EXISTS": {"slug": "herb-bed"},
    "PROPOSAL_NO_PROJECT": {"slug": "herb-bed"}, "PROPOSAL_CHANGED": {"reason": "the tier is not offered"},
}
PROPOSAL_KEYS = [M.PROJECT_TALK_INSTEAD, M.PROJECT_NEW_DRAFT_HERE, M.PROJECT_NEW_DRAFT_NO_CHANNEL,
                 M.PROJECT_NEW_TYPE_LINE, M.PROJECT_NEW_MODULES_LINE, M.PROJECT_NEW_MODULES_NONE,
                 M.PROJECT_NEW_MODEL_LINE, M.PROJECT_COST_LOW, M.PROJECT_COST_MEDIUM, M.PROJECT_COST_HIGH,
                 M.PROJECT_COST_VERY_HIGH, M.PROJECT_COST_UNKNOWN, M.PROJECT_BIND_DRAFT, M.PROJECT_CREATE_HERE_BUTTON,
                 M.PROJECT_CREATE_NO_CHANNEL_BUTTON, M.PROJECT_BIND_HERE_BUTTON, M.PROJECT_CREATED_NO_CHANNEL,
                 M.PROJECT_PROPOSAL_STALE, M.PROJECT_PROPOSAL_EXISTS, M.PROJECT_PROPOSAL_NO_PROJECT,
                 M.PROJECT_PROPOSAL_CHANGED]


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
@pytest.mark.parametrize("message", PROPOSAL_KEYS, ids=[m.name for m in PROPOSAL_KEYS])
def test_every_proposal_text_is_in_each_locale_and_formats_with_its_fields(lang, message):
    from src.locales import en, es, fr, uk
    module = {"en": en, "uk": uk, "fr": fr, "es": es}[lang]
    raw = module.UI_STRINGS[message.value]
    text = raw.format(**PROPOSAL_FIELDS.get(message.name[len("PROJECT_"):], {}))
    assert text and "{" not in text and "}" not in text


# --- `$project help`: the command list and the guide's projects section, in any chat -------------------------------

_GUIDE_PAGE = "https://bot.example.test/cabinet/help/guide"


def _help_handler(commands: Any, page: Optional[str] = _GUIDE_PAGE, binding: Any = "default") -> ConversationHandler:
    if binding == "default":
        binding = ChannelBindingService(FakeChannelBindings())
    return ConversationHandler(coordinator=MagicMock(), agent_factory=MagicMock(), localization=_LOC,
                               commands=CommandServices(project_commands=commands, guide_page_url=page),
                               channel_binding_service=binding)


@pytest.mark.parametrize("platform, channel, channel_type, binding", [
    ("slack", "C0PROJ1", "channel", "default"),    # a project's channel (the service is never asked which)
    ("slack", "C0FREE1", "group", "default"),      # an unbound private channel
    ("slack", "D0DM1", "im", "default"),           # the main chat: direct messages with the bot
    ("telegram", "777", "private", None),          # Telegram, where projects do not live
    ("slack", None, "channel", "default"),         # no channel id at all: no check runs for help
], ids=["project-channel", "unbound-channel", "main-chat-dm", "telegram", "no-channel-id"])
@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
async def test_help_answers_in_every_place_with_the_usage_and_the_sections_link(platform, channel, channel_type,
                                                                                binding, lang):
    commands = Commands()
    reply = await _reply(_help_handler(commands, binding=binding), "project help", platform=platform,
                         channel=channel, channel_type=channel_type, lang=lang)
    url = f"{_GUIDE_PAGE}?lang={lang}#projects"
    assert reply == (_text(lang, M.PROJECT_USAGE, types="`goal`", modules="`learning`") + "\n\n"
                     + _text(lang, M.PROJECT_HELP_GUIDE, url=url))
    assert commands.calls == []


async def test_the_help_link_lands_on_the_guides_projects_section():
    from src.domain.user_guide import PROJECTS_SECTION_ID, SECTION_IDS
    from src.locales.user_guide import guide_for
    reply = await _reply(_help_handler(Commands()), "project help", lang="fr")
    anchor = reply.rsplit("#", 1)[1]
    assert anchor == PROJECTS_SECTION_ID and anchor in SECTION_IDS
    assert any(s.id == anchor for s in guide_for("fr").sections)


async def test_without_a_guide_page_help_names_the_guide_command_instead_of_a_link():
    reply = await _reply(_help_handler(Commands(), page=None), "project help", platform="telegram", channel="777")
    assert reply.endswith("\n\n" + _text("en", M.PROJECT_HELP_GUIDE_FILE))
    assert "`$guide`" in reply and "http" not in reply


async def test_without_the_service_help_is_unavailable_like_every_form():
    assert await _reply(_help_handler(None), "project help") == _text("en", M.PROJECT_UNAVAILABLE)


@pytest.mark.parametrize("lang", ["en", "uk", "fr", "es"])
def test_the_dead_end_and_the_help_reference_point_to_project_help(lang):
    assert "`$project help`" in _text(lang, M.PROJECT_NOT_BOUND)
    assert "`$project help`" in _text(lang, M.COMMANDS_HELP)
