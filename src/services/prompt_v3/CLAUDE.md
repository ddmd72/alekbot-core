# Prompt v3 — rules and traps

- **A token that cannot be loaded is left out with only a warning** (`PromptAssemblyService`): a prompt can lose a section and
  still build. A missing agent profile degrades to an empty profile (`FirestoreAgentProfileRepository.get_agent_profile`); a
  missing blueprint raises `KeyError`.
- **An override replaces only an active token with the same class and category** (`_apply_overrides`); with no match it is ignored.
  A new selectable token needs its default's class and category, or the switch does nothing. A provenance-class token is never
  overridden, and an active `non_overridable` slot blocks the override.
- **Tokens are validated once, at creation, in the TRUSTED zone** (`domain/prompt_v3/token.py`), so they are never scanned at
  assembly; only runtime context (facts, directives, history, query context) is validated as UNTRUSTED, and a block's
  `ValueError` propagates out of the build.
- **There are two `OwnerType` enums** (`domain/prompt.py` and `domain/prompt_v3/slot.py`): check which one a call site imports.
- **`set_override_tokens` is a read then a write, not a transaction:** two concurrent writers to one owner can lose an update.
