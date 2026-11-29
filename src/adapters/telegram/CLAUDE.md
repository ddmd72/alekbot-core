# adapters/telegram — rules and traps

- **The queued handler always answers 200, even on error** (`TelegramWebhookAdapter.handle_queued_update`): a 5xx would make the
  queue retry a turn that is already written.
- **Raw text is cut at 70% of the message limit before MarkdownV2 escaping** (`send_message`, `int(TELEGRAM_MAX_MESSAGE_LENGTH * 0.7)`),
  and `TELEGRAM_CHUNK_SIZE` must stay under that line, or every chunk is truncated again on send.
- **A file URL embeds the bot token** (`bot.get_file()` returns the full URL): never log it. `quiet_third_party_loggers` holds the HTTP
  loggers at WARNING for the same reason.
- **A forwarded message is never a `$` command and never a geo mark** (`forward_origin` is checked in `_process_message`): it is
  someone else's text.
- **Config validation runs before the all-or-nothing guard** (`validate_telegram_config` in `_build_telegram`): a malformed token
  raises at startup, while a missing token or a failed build only leaves the bot running without Telegram.
