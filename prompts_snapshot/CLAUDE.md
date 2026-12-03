# prompts_snapshot — rules and traps

- **A snapshot edit is not live:** this tree mirrors Firestore (the source of truth); a token or profile changes the bot
  only after the upload script writes it and the assembled-template cache expires.
- **The user-chosen language override needs an overridable slot:** every profile that honours it lists `LANG_MIRROR`
  with `non_overridable: false`; a profile that locks or omits the slot makes the language switch do nothing.
- **Write a token's text inside a block.** A sentence outside any `{ ... }` block applies globally and leaks into every
  agent that includes the token. Never redefine personality in a functional token (personality tokens are separate so a
  user can swap a style), and state concrete steps (the action and the check), not "think" or "return result".
- **The token upload scripts in `firestore_utils/` write raw content and never call `SecurityPort`:** a token's text is
  not pattern-checked on the way in, so the PR review of the diff is the only check.
- **The upload replaces a profile's `tokens` map (and any `metadata` map) whole:** the snapshot file is the full list, so a
  token deleted from the file is removed from Firestore on `--apply`; the dry-run prints each as `- tokens.<ID> (removed)`.
  Fields absent from the file (`updated_at`, `uploaded_by`) are kept.
