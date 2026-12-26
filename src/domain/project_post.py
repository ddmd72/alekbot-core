"""What came of a message code posts into a project's channel, without a run (`UserNotificationService.post_to_workroom`).
A caller that must never post twice tells by it whether anything can have reached the owner."""
from enum import Enum


class ProjectPost(str, Enum):
    SENT = "sent"
    NO_ROOM = "no_room"             # the project has no channel to post in, or its owner is locked: nothing was sent
    NOT_STARTED = "not_started"     # something failed before anything was sent: it may be tried again
    UNSURE = "unsure"               # the send broke off: the message, or part of it, may stand in the channel
