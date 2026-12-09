# Every new decision record states its user-guide impact

Human docs: none — the check is a CI rule on decision records; the docs index gains a line, but no human page describes the rule
User guide: none — a repository process rule, nothing a user of the bot sees

**Date:** 2026-12-09
**Status:** Built
**Scope:** `scripts/ci/living_docs_pr_check.py`, `human_docs_contract.md`, `docs/README.md`.

## Decision

The user guide ("How to work with the bot", `src/locales/user_guide/`) is the user-facing help, yet no mechanism kept it
current: the Projects section went stale while project modes and subprojects shipped. The existing per-PR decision-record
check now also requires, in every NEW record, a line `User guide: none — <reason>` or `User guide: <section id>[, <id>]`.
Ids are the guide's fixed anchors (`SECTION_IDS` in `src/domain/user_guide.py`); an unknown id is a problem, and naming
a section requires `src/locales/user_guide/en.py` to change in the same PR (the other languages follow through the
structural parity tests). Existing records are untouched. Same shape as the `Human docs:` line.

## Rejected alternatives

- **Make the guide a living doc with `covers:`.** It would ping on every refactor of covered code, and one code file maps
  to many guide sections, so the ping would carry no signal.
- **A hash or pin of the guide text.** A pin freezes the text; it does not keep it current.
- **A reminder in the PR template only.** Not enforced, so it drifts like the guide did.

## Triggers to revisit

- Records mostly say `User guide: none` while the guide goes stale again (the line became a rubber stamp).
- A guide-relevant change ships without a decision record - then the check belongs on code paths instead.
- The guide's section structure changes so that `SECTION_IDS` no longer names what users look for.
