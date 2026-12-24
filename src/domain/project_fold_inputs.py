"""What the fold task gives the fold and writes for it (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5). Pure: stdlib and
domain only; nothing here reads or writes a file.

The fold call resends the session and appends one message with blocks (`project_fold_request`); the fold task renders
six of them from the project's files and template:
- `template`: the composed template as data — sections in order with their class, id prefix, item cap and item fields,
  the `state.md` cap, the status values, the log line format and tags, the registries with their fields, the notes
  folder, and the next free id of every prefix. Each field is followed by the form a value of it is written in, so the
  model never guesses how a date, a cadence, a choice or an alias list is spelled;
- `fold_rules`: the type's `FOLD.md`, then each attached module's once, in attach order;
- `session`: the project, its type, the generation, the fold date, the session's first day and its turn range;
- `registry_lines`: per registry, the record lines whose id the folded turns name, plus the lines a pre-fold check
  names (data the owner and the agent wrote: in the untrusted wrapper);
- `views`: the code views as they stand before the fold (all but the Passport) and the defects found now (wrapped);
- `awaiting_answers`: the open entries of the agent's awaiting-answers list, one line each, in the untrusted wrapper (the agent's own working
  notes); absent when none is open. The fold answers with `awaiting_answers_outcomes`;
- `rules`: the project's current `rules.md`, the owner's own text, which the fold may only propose a replacement for
  (`owner_drafts`, decision `project_owner_texts_by_draft.md`); wrapped, and empty when there is none.

It also renders what the fold writes besides `state.md` and the registries: the `log.md` append (a session heading,
then the lines) and the archive turns, and computes the small inputs the merge needs (the retired ids, the folded
seqs, the log lines a re-applied computation adds).

Public interface:
    project_file_path(slug, relative) -> str
    next_free_ids(template, state_text, log_text, registry_texts, *, other_states=()) -> Dict[str, str]
    next_free_id(template, ledger, registry_text, log_text) -> str
    retired_ids_from_log(log_text, template) -> List[str]
    render_template_block(template, next_ids, *, part=False) -> str
    render_subprojects_block(children, texts, free_ids, slug, nonce, views) -> str
    render_fold_rules(type_text, module_texts, child_type_texts=()) -> str
    render_session_block(slug, type_name, generation, fold_date, session_start, seqs) -> str
    render_registry_lines(template, slug, registry_texts, session_text, flagged, nonce) -> str
    render_pre_fold_views(views, defects, slug, nonce) -> str
    render_awaiting_answers_block(entries, slug, nonce) -> str
    render_rules_block(rules_text, slug, nonce) -> str
    session_heading(session_start, fold_date, seqs) -> str
    render_log_append(heading, lines) -> str
    archive_turns(turns) -> List[ArchiveTurn]
    fold_turns(turns) -> Tuple[FoldTurn, ...]
    session_seqs_for(state, active_from_seq) -> List[int]
    extra_log_lines(base, recomputed) -> List[str]
    violation_file(violation, template) -> str
    lines_not_naming(lines, relatives) -> List[str]

The module holds functions of one concept (the fold's inputs) on purpose, waiving the one-public-class rule.
"""
import re
from datetime import date
from typing import Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .coaching_hooks import FoldTurn
from .project import ProjectSessionState, ProjectTurn, TurnKind, history_order
from .project_archive import AUTHOR_ASSISTANT, AUTHOR_MEMBER, AUTHOR_OWNER, ArchiveTurn
from .project_awaiting_answers import AskEntry, entry_line
from .project_checks import FoldViolation
from .project_fold import ACCEPTED_PROPOSAL, BASIS_FIELD, DECISION_PREFIX, HUB_NOTE_FIELD, NOTE_BATCH_STAMP
from .subproject import SUBPROJECT_ID, subproject_file_name, subproject_state_path
from .subproject_fold import FoldChild
from .project_template import (
    EMPTY_FIELD,
    FIELD_SEPARATOR,
    MERGED_MARK,
    MERGED_STATUS,
    MODE_TAG,
    QUARANTINED_TAG,
    RETIRED_TAG,
    STATUS_FIELD,
    CodeView,
    FieldKind,
    FieldSpec,
    LedgerFile,
    ProjectTemplate,
    RegistryRole,
    STATE_FILE,
    SectionClass,
    StateSection,
    SUBPROJECT_TAG,
)
from .untrusted_text import wrap_untrusted

PROJECTS_FOLDER = "projects"
_ALIASES_FIELD = "aliases"
_ALIAS_SEPARATOR = "; "      # project_registry.ALIAS_SEPARATOR, the separator code writes when it merges aliases
_INDENT = "    "
_ITEM_WORD = re.compile(r"[A-Z]{1,3}\d+")
_QUOTED_LINE = re.compile(r"^[ \t]*(?:>|&gt;)", re.MULTILINE)      # as a messenger marks one; Slack sends the sign escaped
_TURN_AUTHOR_SYSTEM = "system note"
_ASSISTANT = "assistant"
_OWNER = "owner"


def project_file_path(slug: str, relative: str) -> str:
    """The workspace path of a project file named relative to its folder (`state.md`, `review.md`, `topics/x.md`)."""
    return f"{PROJECTS_FOLDER}/{slug}/{relative}"


# --- ids -------------------------------------------------------------------------------------------------------------

def _numbers(prefix: str, lines: Sequence[str]) -> List[int]:
    pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(prefix)}(\d+)(?![0-9])")
    return [int(found) for line in lines for found in pattern.findall(line)]


def next_free_ids(template: ProjectTemplate, state_text: str, log_text: str,
                  registry_texts: Mapping[str, str], *, other_states: Sequence[str] = ()) -> Dict[str, str]:
    """The next free id of every prefix: one past the highest number of that prefix written anywhere it may still be
    named — for an item prefix any line of `state.md` and of `log.md` (retired lines included: a retired id is never
    reused); for a registry prefix its file and its `[quarantined]` log lines (a line code moved out keeps its id).
    `registry_texts` maps a registry's relative path to its text. `other_states` are the state files of the project's
    subprojects: item ids are one space per family, so their numbers count too."""
    state_lines = [line for text in (state_text, *other_states) for line in text.split("\n")]
    log_lines = log_text.split("\n")
    free: Dict[str, str] = {}
    for section in template.itemised_sections():
        prefix = section.id_prefix or ""
        free[prefix] = f"{prefix}{max(_numbers(prefix, state_lines + log_lines), default=0) + 1}"
    for ledger in template.registries():
        free[ledger.id_prefix] = next_free_id(template, ledger, registry_texts.get(ledger.path, ""), log_text)
    return free


def next_free_id(template: ProjectTemplate, ledger: LedgerFile, registry_text: str, log_text: str) -> str:
    """The next free id of one registry, as `next_free_ids` gives it: one past the highest number of its prefix in its
    file and in its `[quarantined]` log lines (a line code moved out keeps its id, which is never reused)."""
    moved = [line for line in log_text.split("\n") if _quarantined_from(line, template, ledger.path)]
    written = registry_text.split("\n") + moved
    return f"{ledger.id_prefix}{max(_numbers(ledger.id_prefix, written), default=0) + 1}"


def _quarantined_from(line: str, template: ProjectTemplate, path: str) -> bool:
    parsed = template.log_line_format.match(line)
    return parsed is not None and parsed[1] == QUARANTINED_TAG and parsed[2].startswith(f"{path}:")


def retired_ids_from_log(log_text: str, template: ProjectTemplate) -> List[str]:
    """The ids `[retired]` log lines name (the first word of the line's text), in order: an `add` may never reuse one.
    A `[subproject]` line whose first word is an item id and not a subproject id counts too: it is the line of a moved
    item, and the id it left is never given to a new item. Only lines in the template's log format count; a session
    heading never is one."""
    ids: List[str] = []
    for line in log_text.split("\n"):
        parsed = template.log_line_format.match(line)
        if parsed is None or not parsed[2].split():
            continue
        first = parsed[2].split()[0]
        if parsed[1] == RETIRED_TAG or (parsed[1] == SUBPROJECT_TAG and _ITEM_WORD.fullmatch(first)
                                        and SUBPROJECT_ID.fullmatch(first) is None):
            ids.append(first)
    return ids


# --- the template block ----------------------------------------------------------------------------------------------

def _written_form(spec: FieldSpec, ledger: Optional[LedgerFile] = None) -> str:
    """How a value of the field is written, in words."""
    if ledger is not None and spec.name in ledger.code_fields:
        return "written by code from the review results; keep the value the line has"
    if ledger is not None and ledger.role is RegistryRole.CATALOGUE and spec.name == _ALIASES_FIELD:
        form = f"the record's other names, separated by '{_ALIAS_SEPARATOR.strip()} '"
    elif spec.kind is FieldKind.DATE:
        form = "a date, year-month-day in digits (YYYY-MM-DD)"
    elif spec.kind is FieldKind.INT:
        form = "a whole number in digits"
    elif spec.kind is FieldKind.CADENCE:
        form = "a repeat interval: a whole number followed at once by d (days), w (weeks) or m (months)"
    elif spec.kind is FieldKind.CHOICE:
        words = [c for c in spec.choices if c != MERGED_STATUS]
        form = f"one of the words {', '.join(words)}"
        if MERGED_STATUS in spec.choices:
            form += (f"; a record merged into another is written {MERGED_STATUS}{MERGED_MARK}<the id it was merged "
                     "into>, and only a merge edit sets it")
    else:
        form = "free text on one line, without ' · '"
    if spec.required or spec.name == STATUS_FIELD:
        return form + "; never empty"
    return form + f"; empty is '{EMPTY_FIELD}' or an empty string"


def _item_form(section: StateSection, spec: FieldSpec) -> str:
    """How a value of an item field is written; a decision's basis has the form its check reads."""
    if section.id_prefix == DECISION_PREFIX and spec.name == BASIS_FIELD:
        return ("what the decision rests on, which must be the owner's word: when it rests on his own words, an "
                "object {\"turn\": the number turns gives the owner turn that holds them, \"quote\": the words of "
                "that turn it rests on}, from which code copies his exact words; when it rests on his yes to a "
                f"proposal of the agent's, '{ACCEPTED_PROPOSAL} ' followed by the wording of that proposal; on an "
                "update that keeps the basis, the basis as the line holds it; never empty")
    return _written_form(spec)


def _line_shape(record_id: str, specs: Sequence[FieldSpec]) -> str:
    return record_id + "".join(FIELD_SEPARATOR + spec.name for spec in specs)


def _section_lines(section: StateSection) -> List[str]:
    if section.section_class is SectionClass.OWNER_ONLY:
        return [f"- {section.heading} · owner only: the fold never writes it"]
    if section.section_class is SectionClass.REGENERATED:
        if section.view is not None:
            return [f"- {section.heading} · written by code ({section.view.value} view): never in sections"]
        cap = f" · at most {section.max_lines} lines" if section.max_lines is not None else ""
        return [f"- {section.heading} · regenerated: the fold writes its whole text every time{cap}"]
    lines = [f"- {section.heading} · itemised · id prefix {section.id_prefix} · at most {section.max_items} items"]
    if section.fields:
        lines.append(f"{_INDENT}item line: {_line_shape(f'{section.id_prefix}<n>', section.fields)}")
        lines += [f"{_INDENT}{spec.name}: {_item_form(section, spec)}" for spec in section.fields]
    else:
        lines.append(f"{_INDENT}item line: {section.id_prefix}<n> followed by free text")
    return lines


def _ledger_lines(ledger: LedgerFile) -> List[str]:
    role = f" · {ledger.role.value}" if ledger.role is not None else ""
    append_only = " · append-only: rows are added, never edited" if ledger.append_only else ""
    lines = [f"- {ledger.path} · id prefix {ledger.id_prefix}{role}{append_only}",
             f"{_INDENT}record line: {_line_shape(f'{ledger.id_prefix}<n>', ledger.fields)}"]
    lines += [f"{_INDENT}{spec.name}: {_written_form(spec, ledger)}" for spec in ledger.fields]
    return lines


def _notes_noun(template: ProjectTemplate) -> str:
    """What one note is about, as the notes hub names it (its first field: Area's topic, Goal's subject)."""
    hub = next((s for s in template.itemised_sections() if any(f.name == HUB_NOTE_FIELD for f in s.fields)), None)
    return hub.fields[0].name if hub is not None else "topic"


def render_template_block(template: ProjectTemplate, next_ids: Mapping[str, str], *, part: bool = False,
                          file_name: str = STATE_FILE) -> str:
    """The `template` body: the composed template as labelled data, each field with its written form. `part` is the
    template of a subproject's state file: it has no log of its own (the project's part holds the family's log lines),
    so the log lines are left out. `file_name` is the name of the state file the template describes (a subproject's
    own, `s1.md`)."""
    lines: List[str] = []
    if template.project_type is not None:
        lines.append(f"type: {template.project_type.value}")
    if template.status_values:
        lines.append(f"status values: {', '.join(template.status_values)}")
    lines.append(f"fields of an item or record line follow its id, each led by '{FIELD_SEPARATOR}' (a space, a middle "
                 "dot, a space)")
    lines.append(f"{file_name}: at most {template.state_max_chars} characters; its sections, in this order:")
    for section in template.sections:
        lines += _section_lines(section)
    tags = [t for t in template.log_tags if t != RETIRED_TAG]
    if not part:
        lines.append(f"log.md line format: {template.log_line_format.template}")
        lines.append(f"log tags: {', '.join(tags)} ({RETIRED_TAG} and {QUARANTINED_TAG} lines are written by code, and "
                     f"so are {MODE_TAG} lines, one for each mode change the owner confirmed)")
    if template.registries():
        lines.append("registries:")
        for ledger in template.registries():
            lines += _ledger_lines(ledger)
    if template.notes_folder is not None:
        stamp = NOTE_BATCH_STAMP.format(date="<fold date>")
        noun = _notes_noun(template)
        lines.append(f"notes folder: {template.notes_folder} (one file per {noun}, {template.notes_folder}/<{noun}>.md; "
                     f"lines are appended, never rewritten; code puts the line '{stamp}' above each note's lines)")
    if next_ids:
        lines.append(f"next free id: {', '.join(next_ids.values())}")
    return "\n".join(lines)


def render_fold_rules(type_text: str, module_texts: Sequence[Tuple[str, str]],
                      child_type_texts: Sequence[Tuple[str, str]] = ()) -> str:
    """The `fold_rules` body: the type's text, then each module's text once per module name in attach order, then the
    `FOLD.md` of each distinct child type (`child_type_texts`: type name and text; the caller leaves out the project's
    own type, whose text already holds) under the heading `For subprojects of type <type>:`; empty texts dropped."""
    parts = [type_text.strip()] if type_text.strip() else []
    seen: Set[str] = set()
    for name, text in module_texts:
        if name in seen:
            continue
        seen.add(name)
        if text.strip():
            parts.append(text.strip())
    seen_types: Set[str] = set()
    for type_name, text in child_type_texts:
        if type_name in seen_types:
            continue
        seen_types.add(type_name)
        if text.strip():
            parts.append(f"For subprojects of type {type_name}:\n{text.strip()}")
    return "\n\n".join(parts)


def _child_header(child: FoldChild) -> str:
    sub = child.subproject
    kind = f"{sub.template}, {sub.mode}" if sub.mode else sub.template
    header = f"{sub.id} · {sub.title} · {kind} · {sub.description}"
    return f"{header} · closing as {child.closing}" if child.closing is not None else header


def render_subprojects_block(children: Sequence[FoldChild], texts: Mapping[str, str], free_ids: Mapping[str, str],
                             slug: str, nonce: str,
                             views: Mapping[str, Tuple[Mapping[str, str], Sequence[FoldViolation]]]) -> str:
    """The `subprojects` body: per child in id order, a header line (`<id> · <title> · <type>, <mode> · <purpose>`, and
    `closing as <outcome>` when it is folded as closing), its template as a part of the fold (`render_template_block`
    with the family's free ids, for the prefixes it has), its live state file in the untrusted wrapper, and its views
    before the fold with the defects found now (`views`: per child id, the code views and the defects). Always the live
    text, never a snapshot: the prefix may hold none of a child opened in this generation. A child with no text yet is
    shown as having none. Empty without children."""
    blocks: List[str] = []
    for child in sorted(children, key=lambda c: int(c.subproject.id[1:])):
        sid = child.subproject.id
        prefixes = {s.id_prefix for s in child.template.itemised_sections()}
        own_free = {prefix: text for prefix, text in free_ids.items() if prefix in prefixes}
        path = subproject_state_path(slug, sid)
        parts = [_child_header(child), render_template_block(child.template, own_free, part=True,
                                                             file_name=subproject_file_name(sid))]
        live = texts.get(sid, "")
        parts.append(wrap_untrusted(live.strip() if live.strip() else "(no text yet)", nonce=nonce, store="workspace",
                                    ref=f"workspace:{path}", label=subproject_file_name(sid)))
        child_views, defects = views.get(sid, ({}, ()))
        shown = render_pre_fold_views(child_views, defects, slug, nonce,
                                      passport=passport_heading(child.template), relative=path.split("/", 2)[2])
        if shown:
            parts.append(shown)
        blocks.append("\n".join(parts))
    return "\n\n".join(blocks)


def render_session_block(slug: str, type_name: str, generation: int, fold_date: date, session_start: date,
                         seqs: Sequence[int], closing: Optional[str] = None) -> str:
    """The `session` body: what is folded and when; on the last fold of a project the owner closed, the line
    `closing: <outcome>` (the status code writes for this fold)."""
    lines = [
        f"project: {slug}", f"type: {type_name}", f"generation: {generation}",
        f"fold date: {fold_date.isoformat()}", f"session start: {session_start.isoformat()}",
        f"turns: {_turn_range(seqs)}",
    ]
    if closing is not None:
        lines.append(f"closing: {closing}")
    return "\n".join(lines)


def _turn_range(seqs: Sequence[int]) -> str:
    ordered = list(seqs)
    if not ordered:
        return "none (0)"
    return f"{ordered[0]}–{ordered[-1]} ({len(ordered)})"


def _whole_word(record_id: str, text: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(record_id)}(?![0-9A-Za-z])", text) is not None


def render_registry_lines(template: ProjectTemplate, slug: str, registry_texts: Mapping[str, str],
                          session_text: str, flagged: Collection[FoldViolation], nonce: str) -> str:
    """The `registry_lines` body: per registry, its record lines whose id the folded turns name as a whole word
    (`session_text`: their text, tool activity and answers), plus the lines a pre-fold check of that registry names;
    each registry's lines in the untrusted wrapper. Empty when no line qualifies."""
    blocks: List[str] = []
    for ledger in template.registries():
        text = registry_texts.get(ledger.path, "")
        details = [v.detail for v in flagged if v.detail.startswith(f"{ledger.path}:")]
        pattern = ledger.record_pattern()
        kept: List[str] = []
        for line in text.split("\n"):
            found = pattern.fullmatch(line)
            if found is None:
                if line.strip() and any(line.strip() in d for d in details):
                    kept.append(line)
                continue
            record_id = found.group(1)
            if _whole_word(record_id, session_text) or any(_whole_word(record_id, d) for d in details):
                kept.append(line)
        if kept:
            path = project_file_path(slug, ledger.path)
            blocks.append(wrap_untrusted("\n".join(kept), nonce=nonce, store="workspace", ref=f"workspace:{path}",
                                         label=ledger.path))
    return "\n".join(blocks)


def render_pre_fold_views(views: Mapping[str, str], defects: Sequence[FoldViolation], slug: str, nonce: str,
                          passport: str = "", relative: str = "state.md") -> str:
    """The `views` body: each code view as it stands before the fold (heading, then its text), the Passport left out
    (`passport` names its heading), then `defects found now:` with one `- <check>: <detail>` line per defect. In the
    untrusted wrapper (the views quote registry text). Empty when there is nothing to show."""
    parts = [f"{heading}:\n{text.strip()}" for heading, text in views.items() if heading != passport and text.strip()]
    if defects:
        parts.append("defects found now:\n" + "\n".join(f"- {v.check.value}: {v.detail}" for v in defects))
    if not parts:
        return ""
    return wrap_untrusted("\n\n".join(parts), nonce=nonce, store="workspace",
                          ref=f"workspace:{project_file_path(slug, relative)}", label="views")


def render_rules_block(rules_text: str, slug: str, nonce: str) -> str:
    """The `rules` body: the project's current `rules.md` in the untrusted wrapper, as the owner's file stands; "" when
    there is no `rules.md` or it holds nothing."""
    if not rules_text.strip():
        return ""
    return wrap_untrusted(rules_text, nonce=nonce, store="workspace",
                          ref=f"workspace:{project_file_path(slug, 'rules.md')}", label="rules.md")


def render_awaiting_answers_block(entries: Sequence[AskEntry], slug: str, nonce: str) -> str:
    """The `awaiting_answers` body: one `entry_line` per open entry, in the untrusted wrapper (the agent wrote them: data). Empty
    when there is no entry."""
    if not entries:
        return ""
    return wrap_untrusted("\n".join(entry_line(e) for e in entries), nonce=nonce, store="workspace",
                          ref=f"workspace:projects/{slug}/awaiting-answers", label="awaiting-answers list")


def passport_heading(template: ProjectTemplate) -> str:
    """The heading of the Passport view, or "" when the template has none."""
    return next((s.heading for s in template.sections if s.view is CodeView.PASSPORT), "")


# --- what the fold writes besides the state --------------------------------------------------------------------------

def session_heading(session_start: date, fold_date: date, seqs: Sequence[int]) -> str:
    """The `log.md` heading of one fold's lines: `## Session <start> – <fold date> · turns <first>–<last>`. Never in
    the log line format, so no reader takes it for a log line."""
    ordered = list(seqs)
    turns = f"{ordered[0]}–{ordered[-1]}" if ordered else "none"
    return f"## Session {session_start.isoformat()} – {fold_date.isoformat()} · turns {turns}"


def render_log_append(heading: str, lines: Sequence[str]) -> str:
    """The text appended to `log.md`: a blank line, the heading, a blank line, then one line each."""
    return "\n" + heading + "\n\n" + "".join(f"{line}\n" for line in lines)


def archive_turns(turns: Sequence[ProjectTurn]) -> List[ArchiveTurn]:
    """The turns as the archive shows them: an owner turn is the owner's message then the assistant's tool activity
    and answer (in full, never the prompt text), an unanswered owner turn the message alone, a member turn the
    member's message under the display name, a background turn the system note then the assistant's part. In the
    history's order (`history_order`), as the session showed them."""
    out: List[ArchiveTurn] = []
    for turn in history_order(turns):
        if turn.kind is TurnKind.MEMBER:
            out.append(ArchiveTurn(turn.seq, turn.created_at, AUTHOR_MEMBER,
                                   turn.author_display_name or AUTHOR_MEMBER, turn.text))
            continue
        if turn.kind is TurnKind.OWNER:
            out.append(ArchiveTurn(turn.seq, turn.created_at, AUTHOR_OWNER, _OWNER, turn.text))
        else:
            out.append(ArchiveTurn(turn.seq, turn.created_at, AUTHOR_ASSISTANT, _TURN_AUTHOR_SYSTEM, turn.text))
        if turn.unanswered is None:
            body = "\n\n".join(part for part in (turn.tool_activity.strip(), turn.answer.strip()) if part)
            out.append(ArchiveTurn(turn.seq, turn.created_at, AUTHOR_ASSISTANT, _ASSISTANT, body))
    return out


def fold_turns(turns: Sequence[ProjectTurn]) -> Tuple[FoldTurn, ...]:
    """The folded turns as the type's half is told of them (`FoldTurn`), in the order given: only an owner turn has words,
    and only words known to have been typed are, with no line quoted from another message among them; another member's
    message is left out."""
    return tuple(FoldTurn(number=turn.seq, id=turn.turn_id, at=turn.message_at or turn.created_at,
                          typed=turn.kind is TurnKind.OWNER and turn.spoken is False and not _QUOTED_LINE.search(turn.text),
                          words=turn.text if turn.kind is TurnKind.OWNER else "", answer=turn.answer,
                          tools=turn.tool_activity)
                 for turn in turns if turn.kind is not TurnKind.MEMBER)


def session_seqs_for(state: ProjectSessionState, active_from_seq: int) -> List[int]:
    """The seqs a fold whose cut starts the next generation at `active_from_seq` folds: the kept turns first, then the
    current generation's turns before that start."""
    return [seq for seq in state.current_seqs() if seq < active_from_seq]


def extra_log_lines(base: Sequence[str], recomputed: Sequence[str]) -> List[str]:
    """The lines of `recomputed` that `base` does not hold, in their order."""
    known = set(base)
    return [line for line in recomputed if line not in known]


_EDIT_ID = re.compile(r"^(?:record|merge) ([A-Z]+)\d+\b")


def violation_file(violation: FoldViolation, template: ProjectTemplate) -> str:
    """The project file (relative path) a violation is about: a registry when its detail leads with the registry's
    path or with a record edit whose id carries the registry's prefix; `state.md` otherwise (the sections, the items,
    the log lines and the turn numbers are all checked against the state)."""
    for ledger in template.registries():
        if violation.detail.startswith(f"{ledger.path}:"):
            return ledger.path
    found = _EDIT_ID.match(violation.detail)
    if found is not None:
        for ledger in template.registries():
            if ledger.id_prefix == found.group(1):
                return ledger.path
    return STATE_FILE


def lines_not_naming(lines: Sequence[str], relatives: Collection[str]) -> List[str]:
    """`lines` without those about one of the files `relatives` (a tagged log line whose text leads with
    `<file>:`, as code writes a quarantined registry line): a file the fold did not write gets no line about it."""
    if not relatives:
        return list(lines)
    marks = tuple(f"] {relative}:" for relative in relatives)
    return [line for line in lines if not any(mark in line for mark in marks)]
