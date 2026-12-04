# The capability catalog is one structured `Feature` list; "how to work" lives only in the guide

Human docs: docs/05_building_blocks/user_cabinet/README.md

**Date:** 2026-12-04
**Status:** Built
**Scope:** `src/domain/capability_catalog.py`, `src/locales/capability_catalog_en.py`, `src/utils/capabilities.py`, `HelpAgent` (`user_guide` intent), the guard tests listed below. Companion of [user_guide_single_source.md](user_guide_single_source.md).

## Context

`HelpAgent` answers the `user_guide` intent with two texts: a catalog of what the assistant can do, then the user guide.
The catalog was one free-text block in `src/utils/capabilities.py`. It repeated, in prose, things the guide also says
(Cabinet click paths, command lines, how to set a feature up), and it named Cabinet places, `$` commands and agents by
hand. Nothing checked those names: a renamed Cabinet row, a removed command or a new agent left the catalog wrong, and
the model then told the user something false with full confidence.

## Decision

1. **One structured list.** The catalog is a tuple of `Feature` values (id, title, one fact per line, Cabinet paths,
   `$` commands, guide targets, manifest intents) inside a `CapabilityCatalog`, kept in
   `src/locales/capability_catalog_en.py` and rendered to Markdown by `src/domain/capability_catalog.py`. English only:
   the model is the sole reader and `SmartAgent` re-presents the answer in the user's language.
   `src/utils/capabilities.py` only renders it and appends `$help`.
2. **"How to work" lives only in the user guide** (`src/locales/user_guide/`, four languages). A feature points at it by
   guide targets (`section` or `section/subsection`); the renderer resolves each against the English guide, so a broken
   target fails at import, not in an answer.
3. **The typed references are checked both ways by tests.** Guide targets resolve in the guide; each `$` command is one
   the dispatcher runs; each Cabinet path lands on a real tab, group and row; each named intent exists in the manifest.
   The other way: every user-facing manifest intent is named by some feature (or listed with a reason), every
   dispatched command is in `$help`, and every Cabinet tab and Settings row is explained by the catalog or listed as
   self-explanatory. A new agent or Cabinet row that the catalog does not cover fails a test.

## The owner's rule for what goes where

- **Into the guide:** everything a person does by hand, or must know to trust the bot.
- **Into the catalog, in one line:** what only the model needs to answer correctly (that a thing exists, its limits,
  the gate in front of it).
- **Dropped:** click-by-click Cabinet step lists. The catalog names a place as a short path and points to the guide; it
  never narrates the clicks.

## Rejected alternatives

- **A free-text catalog with prose tests.** Tests would parse sentences to find a command or a path; a rewording breaks
  them or, worse, slips past them. Typed fields make each reference a value the test reads directly.
- **Generating the catalog from the guide.** The guide is written for a person and approved once per language; the
  model needs a different cut (existence, limits, gates), and a generated one would either repeat the whole guide or
  lose exactly the one-liners the model needs.
- **Wiring the agent to read the repository docs (GitHub).** The repo docs describe the system for engineers and drift
  from what the user sees; the answer would depend on the network and on a public page the owner did not write for
  users. The guide is already the user-facing source and ships with the code.

## Tests that hold it

- `tests/unit/locales/test_capability_catalog.py`: guide references, commands, Cabinet paths, intents (both ways), and
  the size the manifest states for the help answer.
- `tests/unit/domain/test_capability_catalog.py`: the model and renderer (order of lines, `---` between features,
  an unresolved guide target and a malformed catalog are refused).
- `tests/unit/handlers/test_command_mentions.py`: every `$verb` a text mentions is dispatched, and every dispatched verb
  is in `$help` in all four languages.
- `tests/unit/web/test_cabinet_places_in_texts.py`: every Cabinet path in a text resolves, and every Cabinet tab and
  Settings row is covered by the catalog.
- `tests/unit/locales/test_user_guide.py` and `tests/unit/domain/test_user_guide.py`: the guide the catalog points into.

## Triggers to revisit

- A feature the model must describe differently per language (then the catalog stops being English-only).
- The catalog plus guide outgrow one help answer; HelpAgent would then return the catalog and only the guide
  subsections the question needs.
