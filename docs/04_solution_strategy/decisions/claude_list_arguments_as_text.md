# Claude takes a tool's marked list and object arguments as text

**Date:** 2026-12-25
**Status:** Accepted, built.
Human docs: docs/05_building_blocks/model_providers/README.md
User guide: none — how a tool's arguments travel is not something a person uses

## Problem

When Claude calls a tool with an argument that is a list or an object, the provider shows that call to the model in the
next request with every non-Latin letter written as an escape. In a synthetic
probe a Ukrainian text sent as a list took several times the tokens of the same text as a plain string. A course's record tools write such lists all the time, and the
call stays in every later request of the turn.

## Decision

A tool declaration may carry `"text_arguments": [...]`, top-level names of `parameters.properties`
(`domain/text_arguments.py`). Only `ClaudeAdapter` acts on it:

- the named property is declared as a string; its description is the property's own, then the schema the text has to fit;
- the string the model writes is read back into the list or object (`json.loads`, `strict=False`), so `ToolCall.args` is
  what it always was. A string that holds neither stays a string, is logged without its content, and the handler refuses
  it;
- the native tool_use block is left as written, so the history sends the same string back. A call rebuilt from the domain
  object is written with `ensure_ascii=False`.

Marked: `learner_record` (`records`, `evidence`, `lesson_plan`) and `coaching` (`records`). OpenAI, Gemini and Grok read
only a tool's name, description and parameters and send the declaration as before.

The model is no longer held to the argument's shape by the tool's schema; the handlers, which already check
every field, are what holds it.

A stored project prefix takes the new declaration at the project's next request: the tools are part of the prefix key
(`project_prefix_frozen_per_generation.md`), so `PREFIX_VERSION` is not raised, which would also rebuild every project
that has none of these tools. A stored frame without the key is sent as before.

## Alternatives

- **Every tool's list and object arguments at once.** Rejected: most tools are called once with short values, and each
  converted argument gives up the schema on the provider's side. A tool is marked where the calls are long and repeated.
- **The tool itself declaring a string, for every provider.** Rejected: the escaping is one provider's behaviour; the
  others would lose the schema for nothing, and every handler would parse the text itself.
