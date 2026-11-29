# Locales — rules and traps

- **Adding a language touches more places than `LanguageCode`'s docstring lists** ("zero other changes" is stale): the
  `LanguageCode` entry and its `_ENGLISH_NAMES` row (`domain/language.py`), the locale module here and its
  `FileLocalizationAdapter` registry entry, the `LANG_FIXED_<CODE>` token and its `_ALL_LANG_TOKEN_IDS` and
  `_LANG_ALERTS` entries (`services/language_preference_service.py`), the hand-written `<option>` list of the language
  `<select>` in `src/web/static/cabinet.html`, and every per-language table keyed by `LanguageCode`
  (`grep "LanguageCode.FR"`, e.g. `domain/voice_opening.py`). A miss fails only for users of that language.
- **Fallbacks differ and neither raises:** `FileLocalizationAdapter` falls back to English for a language missing from
  its `_REGISTRY` (a forgotten registration shows English UI, no error), while `ResponseChannel.language` defaults to
  `"uk"` (`domain/messaging.py`).
