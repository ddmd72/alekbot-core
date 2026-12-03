<!-- human-doc
about:
  src/domain/config_resolution.py
  src/domain/setting_registry.py
  src/services/configuration_service.py
-->
# Configuration levels

How the system decides which value of a setting applies to a given person, and why it stores settings the way it
does. The machinery, the registry of settings and the owner's administration area are described in
[configuration hierarchy](../05_building_blocks/configuration_hierarchy/README.md).

## The idea: the most specific level wins

A setting can be set at four levels, from the most specific to the most general:

1. **The person.** A value set for one user.
2. **The account.** A value set for everyone in one account.
3. **The system.** A value set for every account at once, stored in one place.
4. **The built-in default.** The value written in the code that owns the setting. It is not stored anywhere.

The value that applies is the one from the most specific level that sets it. If the person has no value, the account's
applies; if the account has none either, the system's; and if nobody has set it, the built-in default. Every answer
comes with its source, so the owner can always see where a value came from.

One rule serves every setting: which specialists a person may use, how much memory a prompt may carry, which tier and
model an agent runs on, how a kind of task is run, which voice provider answers a call, when the daily cost alert
fires. A new setting never invents its own way of inheriting, because per-setting copies of the rule drift apart.

Where a setting has several parts, such as the tier, the effort and the provider for one kind of task, each part
inherits on its own: setting only the tier at one level does not throw away the default effort.

## Why levels store only differences

A level stores only what it changes. Removing a value makes the setting inherit again.

The reason is that a stored copy of the inherited value is a trap. If the account stored the system's current value
"just to be explicit", a later change at the system level would no longer reach that account, and nobody would notice,
because the stored value looks deliberate. Sparse levels keep every real choice visible and let everything else follow
the level above.

The built-in default being code rather than data has a second benefit: a brand new environment, or a test, works with
an empty database.

## Levels have different reach

Not every setting makes sense at every level. Some belong to the whole system only, such as the access list or the size
of a conversation window. Some can be set only for the system or a whole account, never for one person, such as the
cost alert. And some are a person's own decision, such as their personal consents and languages: they are outside this
hierarchy, and nobody else may write them.

Prompts and system skills have their own storage and their own override rules (see
[prompts as data](prompts_as_data.md)); they are not part of this hierarchy.

## The administration area

The system owner edits the three stored levels in an area of the Cabinet that only he can see. Every row shows the
effective value, the level it comes from, and what it would be without its own value. Nothing is written without a
preview that says what changes, for whom and how to revert it; a change that widens who or what can reach the owner's
data needs a fresh proof of identity as well. When the code's default moves under a system value, the area says so.

## What must never break

- **One rule for every setting.**
- **Levels are sparse.** Never store a value equal to what would be inherited.
- **The built-in level is code.** Nobody edits it as data, and the system works with nothing stored.
- **A level that cannot be read is skipped, not fatal.** The system keeps answering from the levels it can read.
- **A person's own settings stay theirs.** The administration area shows them and never writes them.
- **Turning off a specialist is not turning off a feature.** Availability gates delegation to a specialist; a feature
  that must be off needs its own gate where it is entered.

## Decisions behind it

- [Configuration override hierarchy RFC](../10_rfcs/CONFIG_OVERRIDE_HIERARCHY_RFC.md): the rule, the registry and the
  administration area.
- [Two-layer provider override](../04_solution_strategy/decisions/two_layer_provider_override.md).
- [Agent tier default enforcement](../04_solution_strategy/decisions/agent_tier_default_enforcement.md).

## Where to start reading

- `src/domain/config_resolution.py`: the one rule.
- `src/domain/setting_registry.py`: every setting and the levels that may set it.
- `src/services/configuration_service.py`: how the rest of the system asks.
- `docs/05_building_blocks/configuration_hierarchy/README.md`.
