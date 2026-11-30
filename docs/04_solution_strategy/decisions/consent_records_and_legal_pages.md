# Consent records and the legal pages

Human docs: docs/05_building_blocks/user_cabinet/README.md, docs/05_building_blocks/connected_accounts/README.md, docs/05_building_blocks/drive_connections/README.md

Status: decided 2026-11-29 (owner approved the sketch). Part of the privacy work: the 24-hour purge and the data export
are separate changes.

## Decision

- **Two public pages**, `/privacy` and `/terms` (`src/web/static/privacy.html`, `terms.html`, served by the landing
  blueprint), in English only: the English text is the authoritative one. They are linked from the landing footer, the
  sign-in page, the MCP consent page and the Cabinet.
- **A versioned consent per kind** (`domain/consent.py`): `terms`, `mail`, `drive`. Each text has a version constant: a
  date-shaped label that only has to sort after the previous one; the effective date is printed next to it on the
  pages and may differ from the id; the user document holds `consents.<kind> = {version, accepted_at}`, written field by
  field through `UserRepository.update_user_fields`. A record counts only at the current version, so a text change bumps
  the constant and every user is asked again.
- **Any change of a legal page is a new consent round** (owner's rule, 2026-11-30). The terms consent is the Privacy
  Policy and the Terms of Use together (`ConsentKind.TERMS`), so a change of either page bumps that kind's version.
  The guard is in code: `LEGAL_PAGE_DIGESTS` in `domain/consent.py` holds the sha256 of both pages at every version of
  the kind, and `tests/unit/domain/test_consent.py` fails when a page's bytes differ from the row of the current
  version, when a page does not show that version in its `Version` line, or when a row repeats the bytes of another.
  Any byte counts, markup and whitespace included: there is no "small edit" that skips the round. The failure says
  what to do: set a new id in `CURRENT_VERSIONS` that sorts after the previous one, add a row with the new digests,
  put the id and the effective date on both pages. A row of a published version is never edited: the guard's test
  file pins every published row, so a rewritten one fails; a new version's row joins that pin with the next bump.
- **What a signed-in user sees after a bump:** on the next Cabinet visit the Terms & privacy sheet opens on entry
  (once per page load) with Accept as its only button; it can be dismissed and comes back on the next visit. Nothing
  else waits on it: no route checks the terms consent; mail and drive connects check only their own kinds.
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

- A change to either page: bump the terms version in `CURRENT_VERSIONS`, add its row to `LEGAL_PAGE_DIGESTS` and put
  the id and the effective date on both pages, in the same change (the test above fails otherwise).
- A change to what a connection reads or who processes it: bump the mail or drive version (their texts are the
  Cabinet's sheet strings; no digest guards them).
- Users must be held until they accept (a blocking sheet, a server gate on the terms consent): today nothing waits.
- A new connector that reads user data: set `consent=` on its spec in `src/composition/connector_registry.py` and give it a sheet.
- A consent that must hold for a request not made through `/auth/connect/<kind>`: gate that entry point too.
