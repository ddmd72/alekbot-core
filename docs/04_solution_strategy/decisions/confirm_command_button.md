# One confirm button for every command confirmed by code

**Date:** 2026-12-12
**Status:** Accepted. Code: `src/domain/confirm_command.py`, `src/services/command_confirmation/`,
`src/services/confirm_command_choice.py`.

## Decision

`$memory save CODE`, `$skill save CODE` and `$drive-notes erase[-all] CODE` post their command on Slack with one button
whose press does exactly what the pasted command does. One binding kind (`confirm_command`) carries the owner's Slack
user id and the command (`U1:memory:save:ab12`); one click handler (`ConfirmCommandChoice`) ignores any other clicker,
then calls the family's `CommandConfirmationPort`, the same object the typed command calls, and shows its
`ConfirmationResult` in place of the button (kept only while the code can still work). The command text stays in the
message, so Telegram, a failed button post and the owner who pastes lose nothing. A new code-confirmed command gets the
button by registering its confirmation and its label. The specific «Send» and «Save» buttons stay as they are.

## Rejected

- **One handler per command**, as `ExternalTaskSendChoice` and `ProjectDraftSaveChoice` did: three more copies of the
  owner check, the language read and the outcome mapping, and the confirm logic stays in `ConversationHandler`.
- **Replaying the command text through the command dispatcher** with a capturing channel: no structured outcome, so the
  button could not tell done from "try again" and would drop or keep itself by guessing at reply text.

## Revise when

A platform other than Slack gets buttons, a command's code can be confirmed only by someone other than the owner, or a
Slack user id can contain a colon.

Human docs: docs/05_building_blocks/delivery_and_notifications/README.md
User guide: none — the guide's lines stay true: the command still works everywhere, the Slack button is an addition
