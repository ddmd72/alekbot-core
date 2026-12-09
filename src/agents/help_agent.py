"""
Help Agent
==========

Returns a static text in two parts: the catalog of system capabilities and the user guide ("how to work with the
bot") with its page addresses. No LLM calls — pure static lookup.

Triggered by the user_guide intent. The orchestrator (Quick/Smart) answers from the text in the user's language,
in its own words.

To update the capabilities list, edit its content in src/locales/capability_catalog_en.py (rendered by
src/utils/capabilities.py); how to work with a feature goes into the guide, src/locales/user_guide/.
"""

from typing import Optional

from ..agents.base_agent import BaseAgent
from ..domain.agent import AgentMessage, AgentResponse, AgentConfig, AgentIntent
from ..domain.language import LanguageCode
from ..domain.user_guide import GuideGroup, render_markdown
from ..locales.user_guide import guide_for
from ..utils.capabilities import CAPABILITIES_TEXT

# What the second part of the answer is, for the model that reads it (Smart): it explains the part, how the answer is
# used, and what the user can do themselves; the addresses sentence exists only when addresses are wired.
_PREFACE_BASE = (
    "Above is the catalog of what the assistant can do: each feature, how it is switched on in the Cabinet, and the "
    "chat commands. Below is a guide to working well with those features: how memory, chats, projects (a Slack channel for "
    "one long piece of work), skills, working files, cases, outside workers and search fit together, and what the user "
    "can say to set each of them up. "
    "The catalog answers whether something exists and how to turn it on; the guide answers how to organise work with "
    "it; a question may need either part or both. Both are written for the user and run far longer than a chat reply, "
    "so they are material to answer from, not text to pass on: answer the question that was asked, in your own words, "
    "at the length it needs. They are in English here whatever language the user writes in, and that says nothing "
    "about the language of your answer: a phrase from the guide that you suggest the user send is given in the "
    "language of your answer, while a `$` command stays exactly as written, because only that exact text runs."
)
_PREFACE_WITH_PAGE = (
    " Each part of the guide has its own page address, listed after the guide, the first being the whole page; the "
    "page opens without signing in. When your answer draws on a part of the guide, give that part's address; an "
    "answer the guide does not cover needs no address."
)
_PREFACE_FILE = (
    " The user can get the whole guide as a file by sending `$guide`; a command runs only when the user sends it "
    "themselves, so when they want the guide in full, or more than your answer gives, tell them to send it."
)


def _preface(has_page: bool) -> str:
    return _PREFACE_BASE + (_PREFACE_WITH_PAGE if has_page else "") + _PREFACE_FILE


def _addresses(page_url: str, lang: Optional[str]) -> str:
    guide = guide_for("en")
    base = f"{page_url}?lang={lang}" if lang else page_url
    lines = [f"- {guide.title}: {base}"]
    for section in guide.sections:
        lines.append(f"- {section.title}: {base}#{section.id}")
        # One address per subsection, and per part (a group with an id) before its subsections, so an answer can link
        # the exact place; an unlinked group label has none.
        for part in section.parts:
            subsections = part.subsections if isinstance(part, GuideGroup) else (part,)
            if isinstance(part, GuideGroup) and part.id is not None:
                lines.append(f"- {section.title} › {part.title}: {base}#{section.id}/{part.id}")
            lines.extend(f"- {section.title} › {sub.title}: {base}#{section.id}/{sub.id}" for sub in subsections)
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
