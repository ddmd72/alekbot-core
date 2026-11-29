# adapters/slack — rules and traps

- **Verify the signature on the raw, size-capped bytes before parsing anything** (`read_capped_body`, `verify_slack_signature`),
  `url_verification` included: Slack signs it too, and a forged one must never get its challenge echoed.
- **The session lock is per process** (`HTTPModeAdapter._session_locks`). It orders a session's turns only because the main
  service runs with `--max-instances=1` (`cloudbuild-dev.yaml`); raising the cap silently breaks turn ordering.
  `BUSY_WAIT_S` must stay above `NOTICE_AFTER_S` (`src/domain/turn_clock.py`): the wait outlasts the long-turn notice that
  releases the lock. Change both together.
- **The late answer of a long turn is never edited** (`SlackResponseChannel.send_late_answer`): a `chat.update` that lands during
  Slack's asynchronous unfurl of the origin permalink is overwritten by it. Every post is a fresh top-level message.
- **`app_mention` carries no `channel_type`**: the adapter defaults it to `channel`, so a mention command and every DM-only check
  (`$geo`) fail closed. Keep the default.
- **A slash command always answers in the bot's own DM with the user** (`conversations_open`), never in the invoking channel: a DM
  between two humans also has an id starting with `D`, and the bot is not in it.
- **The slash route answers HTTP 200 with an empty body** (`SlackCommandRoute`): a JSON body would be shown as a message. Slack
  never retries a slash command, so its task has no name.
- **A queued `$` question that carries a geo-mark note skips the command branch** (`geo_mark_note is not None` in the turn
  path); do not route it through `_dispatch_command` again.
