"""Where a call bound to a project is sent, as the host's call file service sees it (COACHING_PLATFORM_RFC §6.2
row 21). Pure: stdlib and domain.

`CallTextFileService` keeps a web call's text for the chat or the drive itself; a `project` request (the call verbatim,
built from its reported turns) it hands to the project's type, which knows where the call goes and what its file
holds. Learning's `TutorCallService` is the one implementation: it sends the call to the project its opening names.

Public interface:
    CallFileSource     .send_call(user_id, account_id, text, name, title, opening=None) -> CallTextFileOutcome
"""
from typing import Optional, Protocol

from .call_opening import CallOpening
from .call_text_file import CallTextFileOutcome


class CallFileSource(Protocol):
    """The type's side of a `project` call file."""

    async def send_call(self, user_id: str, account_id: str, text: str, name: str, title: str,
                        opening: Optional[CallOpening] = None) -> CallTextFileOutcome:
        """Send the call's file (`text`, under `name`, titled `title`) to the project `opening` names. Never raises:
        a call that cannot be sent answers `saved` False with its reason (`no_project` without an opening)."""
        ...
