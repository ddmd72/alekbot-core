# Consent records and the legal pages

Human docs: docs/05_building_blocks/user_cabinet/README.md, docs/05_building_blocks/connected_accounts/README.md, docs/05_building_blocks/drive_connections/README.md

Status: decided 2026-11-29 (owner approved the sketch). Part of the privacy work: the 24-hour purge and the data export
are separate changes.

## Decision

- **Two public pages**, `/privacy` and `/terms` (`src/web/static/privacy.html`, `terms.html`, served by the landing
  blueprint), in English only: the English text is the authoritative one. They are linked from the landing footer, the
  sign-in page, the MCP consent page and the Cabinet.
- **A versioned consent per kind** (`domain/consent.py`): `terms`, `gmail`, `drive`. Each text has a version constant (the
  date of its effective day); the user document holds `consents.<kind> = {version, accepted_at}`, written field by
  field through `UserRepository.update_user_fields`. A record counts only at the current version, so a text change bumps
  the constant and every user is asked again.
- **Enforced on the server before OAuth:** `GET /auth/connect/<kind>` for `gmail` needs a current Gmail consent, for
  `google_drive` and `microsoft_onedrive` a current Drive consent; without it no flow is stored and the user is sent to
  `/cabinet?consent=<kind>`, which opens the sheet. A UI that forgets the sheet cannot start a provider consent screen.
- **Three sheets in the Cabinet** (Terms & privacy on entry, Gmail, Drive) in the four UI languages, plus one collapsed
  Settings row "Data & privacy". The drive sheet carries the "Transcribe recordings" choice, off by default; it travels
  through the OAuth flow to the new `DriveConnection` (existing connections keep their stored value).

## Rejected

- **Cookie-style banners:** nothing here sets a tracking cookie; a sheet at the moment of the connect is the consent.
- **One consent per feature switch** (daily review, auto-index, transcription each asking): consent is for what the
  connection reads and who processes it, not for each way the bot uses it; the transcription choice is the one exception
  because it brings in other people's voices.
- **A separate consent collection:** three small records per user belong on the user document, read with it on every
  Cabinet entry; a collection would add a read, an index and a second place to delete.
- **Translated legal pages:** a translation that differs from the English text is a second legal text to keep in sync.

## Triggers

- A change to either page, or to what a connection reads or who processes it: bump the kind's version in
  `CURRENT_VERSIONS` and the date on the page in the same change.
- A new connector that reads user data: set `consent=` on its spec in `src/composition/connector_registry.py` and give it a sheet.
- A consent that must hold for a request not made through `/auth/connect/<kind>`: gate that entry point too.
