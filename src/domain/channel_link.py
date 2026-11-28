"""Why the Cabinet holds back linking a new chat account or phone number (CABINET_DEVICE_SESSIONS_RFC §7.3, §7.7).

A linked Telegram or Slack account talks to the bot as the user, and a linked phone number calls Lelik as the user, so
the link needs what changing the passkeys needs: a fresh proof on the caller's own session (a passkey assertion or a
Google sign-in under `DeviceSessionPolicy.CALL_PASSKEY_GRACE`, `change_proof_fresh`), and, when the user set a facts
PIN, open facts on that session. The values are the routes' answers, shared with the passkey routes and the facts
guard, so the Cabinet page runs the step-up and the PIN entry it already has for those.
"""
from enum import Enum


class LinkRefusal(str, Enum):
    PROOF_REQUIRED = "passkey_required"   # no fresh passkey assertion or Google sign-in on the session
    FACTS_LOCKED = "facts_locked"         # a facts PIN is set and the facts are not open on the session
