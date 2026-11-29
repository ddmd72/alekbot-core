# A disconnected or lost mailbox or drive is purged after 24 hours

Human docs: docs/05_building_blocks/email/README.md, docs/05_building_blocks/drive_connections/README.md, docs/05_building_blocks/user_cabinet/README.md, docs/05_building_blocks/connected_accounts/README.md

**Date:** 2026-11-29 · **Status:** Built · **Supersedes:** MULTI_DRIVE_RFC D9 and I8 (a disconnect keeps the
transcripts) and the 30-day access-loss window, for everything that carries a window. Only a window leads to this
deletion: a disconnect or loss from before the windows keeps the old rules (`ACCESS_LOSS_TTL` stays 30 days for it,
a legacy disconnect keeps and retains its transcripts) until the legacy script gives it a window.

## Decision

One rule for Gmail and every drive (`domain/data_purge_window.py`, `DataPurgeWindowService`). A Cabinet disconnect, or a
grant revoked or expired at the provider (`invalid_grant`), opens a window: `deletes_at = now + 24 h`, stored once on
the Gmail indexing state or the drive connection (every move to DISCONNECTED or NEEDS_RECONNECT); a repeated error never
moves it, and a Cabinet disconnect still revokes at the provider at once. Meanwhile nothing reads the data: no sync, no
search, no memory feed, no archived transcript, not the MCP connector. A reconnect of the same account inside the window
(Gmail: the Google account; a drive: its drive identity, which reopens the DISCONNECTED connection with its id and tag)
closes it and resumes from the kept index; another Gmail account purges the old mailbox first. When it passes,
everything derived goes: mail documents, jobs, reader pages, indexing state; a drive's index, transcripts and parts,
transcript jobs, windows and batches. Memory facts, chat history, drive notes, usage records, the mirror ledger and root
(the bot's record of the files it wrote on the drive) and the files on the owner's drive stay. At the end the sweep re-reads the live Gmail grant (the same account usable
again closes the window), the Gmail purge stops before any step once the window is gone, and the drive tick re-reads
its connection after its lease; a reconnect inside the window resumes (`kept_at`), one after it still deletes. The
owner gets one ops alert per open window per hour (`alerted_at`), one on
deletion, one on a cancel; the user one chat notice.

## Rejected

- **Keep the transcripts after a disconnect (D9, I8):** paid audio is not bought twice, but the data outlives the
  consent the owner just withdrew.
- **A 30-day window:** a month of other people's mail and speech kept for a reconnect that comes the same day if at all.

## Triggers

The hourly `reconnect_notice_sweep` (alerts, notices, the Gmail purge, the drive deletion alert), the drive tick
(`access_action` → the drive purge, which stamps `purged_at`), the connect activations (cancel or purge). What was
disconnected or lost before the windows gets one from `scripts/gdpr/open_legacy_purge_windows.py` (dry run by default,
`--apply`); the end of a window on a drive with nothing indexed deletes the heads old disconnects marked retained.
