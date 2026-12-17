# Domain — rules and traps

- **`wrap_system` adds lines around a note, never inside it** (`system_fingerprint.py`): the note's text stays word for
  word, because a protocol token may name it verbatim. Never edit the text on the way in.
- **`LanguageCode.from_str(value, default=None)` never returns `None`:** it falls back to `UK`, so a bad value becomes
  Ukrainian silently. Validate with `LanguageCode.is_supported` (exact lowercase) before parsing when "unknown" matters.
- **`apply_rrf_ranking` (`rrf.py`):** the first appearance of a key supplies the returned object, and a key repeated
  inside one list counts twice. Pass lists already free of repeats.
- **`SmartDeduplication.is_duplicate(new_text, existing_text, similarity)` is asymmetric:** the candidate goes first, the
  stored one second (a candidate with more detail is not a duplicate); swapping them changes the verdict.
- **Fact-write rules live in `PassActor` rows (`pass_actor.py`) and nowhere else:** only the janitor sets `stale`
  (`fact_lifecycle_sweep.py`; consolidation accepts `CURRENT` only), and the mail pass never sets a directive
  (`may_set_directive=False`, mail is third-party text). A pass rule written outside the table drifts.
- **Overflow ceiling:** the session store passes `overflow_window` a ceiling of `OVERFLOW_CEILING_WINDOWS` (2) windows
  (`adapters/firestore_session_store.py`); past it the oldest batches are dropped without a hand-off, the one lossy path. Lowering a window lowers the ceiling with it, so sessions whose
  hand-offs keep failing can pass it at once; planned batches keep the sizes they were first formed with
  (`consolidation_window.py`).
- **`SessionMode.write_consolidation` has no reader:** do not rely on it to restrict anything.
- **`document_limits.py` stays stdlib-only:** the drive parser child process imports it. Its `MAX_FILE_BYTES` and
  `workspace.MAX_FILE_BYTES` (`workspace.py`) are different constants with the same name; never merge them.
- **A work-unit `kind` is one of the `SCOPE_*` constants of `memory_telemetry.py`,** so the BigQuery column stays
  groupable; do not pass a free string.
- **Geo mark text is a description, never an imperative** (`geo_mark.py`): `render_mark_text` is persisted in a user
  message and the consolidator reads it as the owner's words, so a rule there becomes a standing directive. Only
  `render_call_note` (never persisted) may state a rule. The automatic call-start share is a call note only, never a
  mark (`GeoSource.CALL_START`: `render_mark_text` refuses it); only its place in words (`call_place_text`, no
  coordinates) leaves the call, with a kept call note to the memory inbox (`decisions/lelik_call_summary_keep.md`).
- **`secret_digest.fingerprint` is for logs only:** 8 hex characters, never a lookup key and never applied to a guessable
  value.
- **A model written as a whole document gets `extra="forbid"`** (`FactReviewQuestion`, `fact_review_question.py`): an unknown
  stored field is then loud, never dropped by the next whole-document write. A list read skips a document that no longer
  validates (`FirestoreFactReviewStore._readable`), so a write must never be driven from a list read's result.
