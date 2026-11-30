"""
Help Agent
==========

Returns a static description of system capabilities and the user guide ("how to work with the bot").
No LLM calls — pure static lookup.

Triggered by the get_help intent. The orchestrator (Quick/Smart) re-presents
the result in the user's language via LANG_MIRROR/LANG_FIXED.

To update the capabilities list, edit src/utils/capabilities.py.
"""

from typing import Optional

from ..agents.base_agent import BaseAgent
from ..domain.agent import AgentMessage, AgentResponse, AgentConfig, AgentIntent
from ..domain.language import LanguageCode
from ..domain.user_guide import render_markdown
from ..locales.user_guide import guide_for
from ..utils.capabilities import CAPABILITIES_TEXT

# What the second part of the answer is, for the model that reads it (Smart): it explains the part, how the answer is
# used, and what the user can do themselves; the addresses sentence exists only when addresses are wired.
_PREFACE_BASE = (
    "The part below is a guide to working well with the assistant: how memory, chats as projects, skills, working "
    "files, cases, outside workers and search fit together, and what to say to make each of them work. It is written "
    "for users and is in English here, although the user has it in their own language. Treat it as source material, "
    "not as text to forward: answer the user in their language, in your own words and briefly, covering only what "
    "their question needs."
)
_PREFACE_WITH_PAGE = (
    " Each part of the guide has its own page address, listed after the guide, and the whole page is the first "
    "address; point the user to the address of the part that covers their question."
)
_PREFACE_FILE = (
    " The user can get the whole guide as a file by sending `$guide` themselves; you cannot send commands on their "
    "behalf, so tell them to send it if they want it."
)


def _preface(has_page: bool) -> str:
    return _PREFACE_BASE + (_PREFACE_WITH_PAGE if has_page else "") + _PREFACE_FILE


def _addresses(page_url: str, lang: Optional[str]) -> str:
    guide = guide_for("en")
    base = f"{page_url}?lang={lang}" if lang else page_url
    lines = [f"- {guide.title}: {base}"]
    lines.extend(f"- {section.title}: {base}#{section.id}" for section in guide.sections)
    return "\n".join(lines)


class HelpAgent(BaseAgent):
    """
    Thin agent that returns a static description of system capabilities.

    Zero LLM calls — zero tokens, minimal latency.
    Language handling delegated to the orchestrator.
    """

    def __init__(self, config: AgentConfig, guide_page_url: Optional[str] = None) -> None:
        super().__init__(config)
        self._guide_page_url = guide_page_url

    async def can_handle(self, message: AgentMessage) -> bool:
        return message.intent == AgentIntent.QUERY

    async def execute(self, message: AgentMessage) -> AgentResponse:
        self._on_agent_start("get_help")
        text = self._build_text(message.context.get("ui_language"))
        self._on_agent_success(char_count=len(text), output_text=text)
        return AgentResponse.success(
            task_id=message.task_id,
            agent_id=self.agent_id,
            result=text,
            confidence=1.0,
        )

    def _build_text(self, ui_language: object) -> str:
        # Only a code of the known UI languages becomes `?lang=`; anything else leaves the page to the phone's language.
        lang = ui_language.lower() if isinstance(ui_language, str) and LanguageCode.is_supported(ui_language.lower()) else None
        parts = [CAPABILITIES_TEXT, "\n---\n\n", _preface(bool(self._guide_page_url)), "\n\n",
                 render_markdown(guide_for("en"))]
        if self._guide_page_url:
            parts.append("\n" + _addresses(self._guide_page_url, lang) + "\n")
        return "".join(parts)
