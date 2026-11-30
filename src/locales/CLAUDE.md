# Locales — rules and traps

- **Fallbacks differ and neither raises:** `FileLocalizationAdapter` falls back to English for a language missing from
  its `_REGISTRY` (a forgotten registration shows English UI, no error), while `ResponseChannel.language` defaults to
  `"uk"` (`domain/messaging.py`).
