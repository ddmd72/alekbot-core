"""The final message of a fold request (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.5). Pure: stdlib and domain only.

The fold resends the last owner turn's request frame and the session's history unchanged, so the provider cache holds,
and appends ONE user message: the `OUTPUT_FORMAT_PROJECT_FOLD` instruction followed by the blocks code builds, all
inside one note keyed with the frame's generation key (`wrap_system`). The token text names the blocks; it never holds a
placeholder, so the block names here are a contract with it.

Blocks, in this order (`FOLD_BLOCK_ORDER`); a block with no body is left out:
- `fold_rules`, `template`, `session`, `registry_lines`, `views` (and `rules`, below): rendered by the fold task (slice B4), which reads the
  template, the log and the registries; given to the agent as plain bodies.
- `turns`: built here from the folded turns (`render_turns_block`): one line per turn, `<seq> · <UTC day> · <kind>`,
  ` · kept` on a turn kept from an earlier session. The conversation shows no numbers or dates, and `keep`,
  `off_topic` and the log's date range need them.
- `state`: the live `state.md`, only when it differs from the snapshot the frame's system prompt carries
  (`state_block_needed`); its text is data (the fold writes it, a module attach inserts sections; a model command is
  refused), so it sits in the untrusted wrapper.
- `subprojects`: rendered by the fold task when the project has open subprojects (`render_subprojects_block`): per
  child its header, template, live state file and views; the fold answers with `subprojects` (one part per child).
- `awaiting_answers`: rendered by the fold task: the open entries of the agent's awaiting-answers list in the untrusted wrapper; absent when no
  entry is open.
- `rules`: rendered by the fold task: the project's current `rules.md`, in the untrusted wrapper; left out when there
  is none. The fold proposes the whole new `rules.md` (`owner_drafts`), so it must see the lines that stay.

The fold call's result (`FoldCallResult`) and its failure codes (`FOLD_*`, the prefix of the failed response's error,
so the fold task can branch on them) live here too: one concept, waived on purpose from the one-public-class rule.

Public interface:
    FOLD_BLOCK_ORDER, TURN_KIND_LABELS, FOLD_* failure codes, FoldCallResult
    render_turns_block(turns, kept_seqs) -> str
    state_block_needed(live_state, snapshot, frame_generation, generation) -> bool
    render_state_body(live_state, slug, nonce) -> str
    render_fold_message(instruction, blocks, key) -> str
"""
from dataclasses import dataclass
from datetime import timezone
from typing import Any, Collection, Dict, Mapping, Optional, Sequence

from .llm import UsageMetadata
from .project import ProjectTurn, TurnKind
from .project_fold import FoldOutput
from .project_prompt import project_state_path
from .system_fingerprint import wrap_system
from .untrusted_text import wrap_untrusted

FOLD_BLOCK_ORDER = ("fold_rules", "template", "session", "turns", "state", "subprojects", "rules", "awaiting_answers", "registry_lines", "views")
TURN_KIND_LABELS = {TurnKind.OWNER: "owner", TurnKind.MEMBER: "member", TurnKind.BACKGROUND: "system note"}
CODE_BLOCKS = frozenset({"turns", "state"})   # built by the fold agent itself, never given

# Why a fold call failed: the start of the failed response's error. The fold task decides what follows (retry, rebuild
# the frame from the project's setting, fail the task); the agent writes nothing in any case.
FOLD_NO_PROJECT = "fold_no_project"
FOLD_NO_FRAME = "fold_no_frame"                    # no owner turn stored a frame yet
FOLD_STALE_FRAME = "fold_stale_frame"              # the frame's provider or model is not the project's now, or no key
FOLD_TURNS_MISSING = "fold_turns_missing"          # a folded turn is no longer in the session
FOLD_BAD_INPUT = "fold_bad_input"                  # the caller's input is malformed
FOLD_PROMPT_UNAVAILABLE = "fold_prompt_unavailable"  # the OUTPUT_FORMAT_PROJECT_FOLD token did not assemble
FOLD_INVALID_OUTPUT = "fold_invalid_output"        # the one answer was a tool call or not a valid fold object
_UNANSWERED_OWNER = "unanswered owner"
_KEPT = "kept"
_SEPARATOR = " · "
_INDENT = "    "


def _kind(turn: ProjectTurn) -> str:
    if turn.kind is TurnKind.OWNER and turn.unanswered is not None:
        return _UNANSWERED_OWNER
    return TURN_KIND_LABELS[turn.kind]


def render_turns_block(turns: Sequence[ProjectTurn], kept_seqs: Collection[int]) -> str:
    """The `turns` body: one line per turn in the given order, its seq, the UTC day it was stored and its kind, and
    `kept` when it is one of `kept_seqs` (kept verbatim from an earlier session)."""
    lines = []
    for turn in turns:
        fields = [str(turn.seq), _utc_day(turn), _kind(turn)]
        if turn.seq in kept_seqs:
            fields.append(_KEPT)
        lines.append(_SEPARATOR.join(fields))
    return "\n".join(lines)


def _utc_day(turn: ProjectTurn) -> str:
    """The UTC day the turn was stored; a naive time is read as UTC."""
    created = turn.created_at
    if created.tzinfo is not None:
        created = created.astimezone(timezone.utc)
    return created.date().isoformat()


def state_block_needed(live_state: Optional[str], snapshot: str, frame_generation: Optional[int],
                       generation: int) -> bool:
    """True when the live `state.md` must be sent: it was read (not None) and the frame's system prompt does not carry
    it — the frame is of another generation (its snapshot is older), or the live bytes differ from this generation's
    snapshot. Equal bytes: no block (the snapshot in the frame already shows it)."""
    if live_state is None:
        return False
    return frame_generation != generation or live_state != snapshot


def render_state_body(live_state: str, slug: str, nonce: str) -> str:
    """The `state` body: the live file in the untrusted wrapper (data, no authority of the system)."""
    path = project_state_path(slug)
    return wrap_untrusted(live_state.strip(), nonce=nonce, store="workspace", ref=f"workspace:{path}",
                          label=path.rsplit("/", 1)[-1])


def _block(name: str, body: str) -> str:
    indented = "\n".join(f"{_INDENT}{line}" if line.strip() else "" for line in body.strip("\n").split("\n"))
    return f"{name} {{\n{indented}\n}}"


def render_fold_message(instruction: str, blocks: Mapping[str, Optional[str]], key: str) -> str:
    """The fold's final message text: the instruction, then each block of `FOLD_BLOCK_ORDER` that has a non-empty
    body, all inside one note keyed with `key`. A block name outside the order raises ValueError (a name the token
    does not know would reach the model unexplained)."""
    unknown = sorted(set(blocks) - set(FOLD_BLOCK_ORDER))
    if unknown:
        raise ValueError(f"unknown fold blocks: {unknown}")
    parts = [instruction.strip()]
    for name in FOLD_BLOCK_ORDER:
        body = blocks.get(name)
        if body and body.strip():
            parts.append(_block(name, body))
    return wrap_system("\n\n".join(parts), key)


@dataclass(frozen=True)
class FoldCallResult:
    """One successful fold call: the parsed fold, the fold object it was parsed from (scrubbed of the key; what the
    fold task stores as the pending fold's output), the frame it was sent on, the token usage summed over the calls
    made (one, or two after a retry)."""
    fold: FoldOutput
    output: Dict[str, Any]
    frame_owner_seq: int
    frame_generation: Optional[int]
    usage: UsageMetadata
    calls: int
