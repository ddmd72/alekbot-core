"""What a specialist's result is, as a fact about the result. Pure: stdlib only.

Each intent of the agent registry declares the nature of the result it returns (`AgentDescriptor.result_nature`). The
registry states only what the result IS; what a consumer does with that (the playbook's ranking, for one) is the
consumer's mapping, kept in the consumer's own module.
"""
from __future__ import annotations

from enum import Enum


class ResultNature(str, Enum):
    WEB_CONTENT = "web_content"    # something found on the web, or the content of a fetched page
    FILE_CONTENT = "file_content"  # the content of a file or an attachment
    FINDINGS = "findings"          # an answer drawn from the owner's own data: mail, drive, a domain study
    ACTION_DONE = "action_done"    # an action performed or acknowledged: a document made, a reminder set, a date computed
    REFERENCE = "reference"        # a lookup for the bot's own reference: the owner's remembered facts, a place, a route
