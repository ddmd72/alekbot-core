"""Slack's Block Kit limits that more than one of our block builders applies (so no builder imports another's adapter)."""

# Slack's limit for the text of a section block (and of the other text objects we use).
MAX_TEXT_CHARS = 3000
# Slack's limit for the text of a button; a domain option label is at most this long (pinned by a test).
MAX_BUTTON_TEXT_CHARS = 75
ELLIPSIS = "…"
