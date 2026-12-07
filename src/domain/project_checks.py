"""The names of the fold's checks and the record of one finding (PROJECT_CHANNELS_RFC §5.5, §5.7). Pure: stdlib only.

They live apart from `project_fold` so the registry code (`project_registry`) reports through the same vocabulary
without importing the fold; `project_fold` re-exports both names.

The module holds two small types of one concept (a check finding) on purpose, waiving the one-public-class rule.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Tuple

from .ui_messages import UIMessage


class FoldCheck(str, Enum):
    """The name of a violated rule or a repaired defect; the value is what feedback and logs carry."""

    HEADING_MISSING = "heading_missing"
    HEADING_OUT_OF_ORDER = "heading_out_of_order"
    HEADING_MALFORMED = "heading_malformed"
    HEADING_REPEATED = "heading_repeated"
    STATE_OVER_CAP = "state_over_cap"
    ITEM_CAP_EXCEEDED = "item_cap_exceeded"
    ITEM_IN_WRONG_SECTION = "item_in_wrong_section"
    ID_VANISHED = "id_vanished"
    ID_IN_REGENERATED_SECTION = "id_in_regenerated_section"
    RETIRED_ID_STILL_PRESENT = "retired_id_still_present"
    ITEM_ID_REUSED = "item_id_reused"
    LOG_LINE_FORMAT = "log_line_format"
    LOG_TAG_UNKNOWN = "log_tag_unknown"
    LOG_DATE_INVALID = "log_date_invalid"
    LOG_DATE_OUT_OF_RANGE = "log_date_out_of_range"
    LOG_RETIRED_BY_MODEL = "log_retired_by_model"
    TURN_NOT_IN_SESSION = "turn_not_in_session"
    TURN_LISTED_TWICE = "turn_listed_twice"
    REGENERATED_SECTION_MISSING = "regenerated_section_missing"
    REGENERATED_SECTION_EMPTY = "regenerated_section_empty"
    SECTION_NOT_REGENERATED = "section_not_regenerated"
    ITEM_UNKNOWN_PREFIX = "item_unknown_prefix"
    ITEM_ADD_EXISTS = "item_add_exists"
    ITEM_UNKNOWN_ID = "item_unknown_id"
    ITEM_EDITED_TWICE = "item_edited_twice"
    # --- C1: types, modules and registries (§5.7)
    SECTION_IS_CODE_VIEW = "section_is_code_view"
    REGENERATED_SECTION_SHRANK = "regenerated_section_shrank"
    ITEM_FIELDS_INVALID = "item_fields_invalid"
    STATUS_MISSING = "status_missing"
    STATUS_UNKNOWN = "status_unknown"
    DECISION_RETIRE_NO_REASON = "decision_retire_no_reason"
    DECISION_SUPERSEDER_UNKNOWN = "decision_superseder_unknown"
    APPEND_OUTSIDE_NOTES = "append_outside_notes"
    TOPIC_NOTE_MISSING = "topic_note_missing"
    CONTRADICTION_FLAGGED = "contradiction_flagged"
    CONTRADICTION_NOT_LOGGED = "contradiction_not_logged"
    RECORD_UNKNOWN_PREFIX = "record_unknown_prefix"
    RECORD_ADD_EXISTS = "record_add_exists"
    RECORD_UNKNOWN_ID = "record_unknown_id"
    RECORD_EDITED_TWICE = "record_edited_twice"
    RECORD_FIELD_UNKNOWN = "record_field_unknown"
    RECORD_FIELD_INVALID = "record_field_invalid"
    RECORD_CODE_FIELD = "record_code_field"
    RECORD_STATUS_INVALID = "record_status_invalid"
    RECORD_APPEND_ONLY = "record_append_only"
    RECORD_MERGE_INVALID = "record_merge_invalid"
    REGISTRY_ID_DUPLICATE = "registry_id_duplicate"
    REGISTRY_LINE_MALFORMED = "registry_line_malformed"
    REGISTRY_LINE_NOT_RECORD = "registry_line_not_record"
    REGISTRY_ID_VANISHED = "registry_id_vanished"
    REGISTRY_ROW_CHANGED = "registry_row_changed"
    REGISTRY_RECORD_RESTORED = "registry_record_restored"
    REGISTRY_MERGED_TARGET_UNKNOWN = "registry_merged_target_unknown"
    REGISTRY_DUPLICATE_NAME = "registry_duplicate_name"
    REGISTRY_CODE_FIELD_RESET = "registry_code_field_reset"
    CHRONOLOGY_REF_UNKNOWN = "chronology_ref_unknown"
    # --- C1 review round: checks fail closed
    ITEM_ID_DUPLICATE = "item_id_duplicate"
    ITEM_ID_NOT_CANONICAL = "item_id_not_canonical"
    RECORD_REVIEW_BY_FOLD = "record_review_by_fold"
    REGISTRY_MERGE_CHAIN = "registry_merge_chain"
    REGISTRY_DATE_IN_FUTURE = "registry_date_in_future"
    # --- C1 review round 3: a defect of the old state never blocks (code repairs it, with a warning)
    REGISTRY_LINE_QUARANTINED = "registry_line_quarantined"
    REGISTRY_ID_CANONICALISED = "registry_id_canonicalised"
    # --- knowledge kept across sessions: decisions with a basis, materials by reference
    DECISION_BASIS_UNGROUNDED = "decision_basis_ungrounded"
    DECISION_QUOTE_NOT_OWNERS = "decision_quote_not_owners"
    DECISION_WITHOUT_OWNER_TURN = "decision_without_owner_turn"
    DECISION_NOT_LOGGED = "decision_not_logged"
    MATERIAL_REF_MISSING = "material_ref_missing"
    # --- ways of working: the Now list's limit, the agent's own Agenda
    REGENERATED_SECTION_TOO_LONG = "regenerated_section_too_long"
    AGENDA_RETIRE_NO_REASON = "agenda_retire_no_reason"
    # --- a final status comes only from the owner's close
    STATUS_SET_BY_CLOSE_ONLY = "status_set_by_close_only"
    # --- subprojects: the family fold's part for every child, and for no other
    SUBPROJECT_PART_MISSING = "subproject_part_missing"
    SUBPROJECT_PART_UNKNOWN = "subproject_part_unknown"
    # --- the note on where the conversation stopped: sent with every message of the next generation
    THREAD_TOO_LONG = "thread_too_long"


@dataclass(frozen=True)
class FoldViolation:
    """One violated rule (or, in `FoldApplication.warnings`, one repaired defect) with a one-line detail fit to be fed
    back to the model."""

    check: FoldCheck
    detail: str
    # What the owner reads for a repaired defect (a warning): a UI string of the owner's language and its fields
    # (identifiers, paths and quoted file text only). `detail` stays English: it is for the model and the logs.
    notice: Optional[UIMessage] = field(default=None, compare=False)
    notice_fields: Tuple[Tuple[str, str], ...] = field(default=(), compare=False)


def warning(check: FoldCheck, detail: str, notice: UIMessage, **fields: object) -> FoldViolation:
    """A repaired defect: `detail` for the model and logs, `notice` with `fields` for the owner."""
    return FoldViolation(check, detail, notice, tuple((k, str(v)) for k, v in fields.items()))
