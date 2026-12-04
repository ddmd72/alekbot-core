# A project's Brief and rules.md change only by the owner's save of a draft the bot made

Human docs: docs/05_building_blocks/project_channels/README.md

**Date:** 2026-12-02
**Status:** Built (project channels, owner texts)
**Scope:** `src/domain/project_owner_text.py`, `src/domain/project_draft.py`, `src/domain/project_draft_receipt.py`,
`src/services/project_text_service.py`, `src/services/project_draft_service.py`, `src/services/project_draft_save_choice.py`,
`src/infrastructure/project_text_tools.py` (`propose_project_text`), `src/services/project_fold_task.py` (`owner_drafts`,
notices in the project channel), `src/adapters/firestore_project_draft_repository.py`,
`src/adapters/firestore_project_store.py`
(`replace_state_snapshot`), `src/services/workspace_service.py` (`replace_owner_file`), `src/domain/project_command.py`
(`$project save`). RFC: `docs/10_rfcs/PROJECT_CHANNELS_RFC.md` §11. Closes the trigger of `project_owner_only_files.md`.

## Context

Two texts of a project bind every later turn and session: the Brief (the owner-only section of `state.md`, titled by
the type: Standard in an Area) and `rules.md`. Both sit in the project block of the cached system prompt as the
project's own text. `project_owner_only_files.md` closed both to every model command and every background write and
left open how the owner writes them. Typing a whole Brief or rules file into chat is not how the owner works; the
assistant is the one that notices "this should be a rule", and the fold is the one that reads the whole session.

## Decision

- **The bot drafts, code checks, the owner saves.** Smart on the owner's own interactive turn in the project's channel
  (the `propose_project_text` tool, offered only there and bound to that turn's project) and the fold (its optional
  `owner_drafts` key) propose the whole new text of one target with a reason. Nothing is written by the proposal.
- **Checks before a draft is stored** (`ProjectTextService.draft`, refused with a one-line reason the drafter can fix):
  a non-empty text within its cap (Brief 4,000 characters, rules 8,000), a non-empty reason within 400; a Brief with no
  line starting `## ` (it would start another section of `state.md`) whose replacement adds no `check_state` defect; a
  text that differs from the current one; the text and the reason pass the security check as UNTRUSTED. The draft
  records its base: the `rules.md` generation, or the digest of the current Brief body.
- **The owner sees the exact text.** The draft is posted as a literal notice whose file is the new text byte for byte,
  with the reason, then the command `$project save CODE` alone; on Slack that command message carries a Save button
  whose click ends in the same save. The command is sent only after the notice was posted.
- **Only the owner's save writes.** The click (the clicker resolved by IAM; another user's code never matches) or the
  owner's own `$project save CODE`, from any chat. A save is refused, writing nothing, when the draft is gone (used,
  expired after 7 days, wrong code), the project is gone or has no channel, the security check flags it again, or the
  target changed since the draft (stale: the base no longer matches, or the write met another generation).
- **In force from the next message** (amended 2026-12-04, `project_prefix_frozen_per_generation.md` § "Nothing
  mid-session"). The turn after the save quotes the saved text in its stored frame, so the model follows it from then
  on; the project block, keyed by the generation alone, takes it at the next fold (the cut builds the snapshot from the
  live `state.md`, the next block reads the live `rules.md`). A Brief save no longer replaces the generation's snapshot:
  doing so, like keying the block with the `rules.md` generation, rewrote the whole cached prefix on every save.
- **A Brief save needs no fold to be absent.** The fold never writes the owner-only section and re-applies its writes
  over the live text, so a Brief write between two folds commutes with the fold; the save retries once when the fold's
  write landed in between.
- **Every project message goes to the project's channel** (owner decision, the same day): fold drafts and every fold
  notice (warnings, stuck, cannot fold) post to the project's bound channel; only a project with no channel (an unbind
  fold) reaches the owner's main chat.
- **One draft path for every kind** (owner decision of the same day, the conversational management of projects): the
  owner texts are the first two kinds (`brief`, `rules`) of a general project draft. One store (`{prefix}project_drafts`),
  one `$project save CODE`, one Save button binding; the save dispatches a draft to the applier of its `kind`
  (`ProjectDraftService`). Later kinds (create, bind, attach, detach, model, unbind) add an applier, not a second path.
- **A fold proposal is posted once, after the cut.** A refused proposal becomes a line of the fold's warning notice; a
  re-delivery after the cut answers stale and posts nothing.

## Alternatives rejected

- **The owner types the text** (`$project brief <text>`, `$project rules <text>`). A whole document in one chat line,
  with no help from the assistant that noticed the need; kept out, the reserved words still answer "not available yet".
- **The model writes on the owner's explicit request.** A model cannot verify who asked or that the text is what the
  owner saw; a member's message or a tool result can carry the request (`project_owner_only_files.md`).
- **Apply the Brief at the next fold only.** The owner asked for the change to hold from the next message.
- **A diff instead of the whole text.** A diff the owner cannot read in one look; the whole text in a file is what
  they save.

## Triggers to revisit

- A third origin of drafts is proposed (another agent, a background run): it must stay a draft the owner saves.
- The owner asks to edit a draft before saving: a new path, still ending in the owner's save of the exact text shown.
- The fold starts writing an owner-only section: the commutation above no longer holds.
