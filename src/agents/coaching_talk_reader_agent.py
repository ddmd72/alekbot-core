"""
CoachingTalkReaderAgent — the model call that reads a finished sitting of a language programme and notes what the
learner's own words show about single points of the language (the pack's "bricks").

Public interface:
    AGENT_TYPE = "coaching_talk_reader"
    CoachingTalkReaderAgent(config, execution_context, prompt_builder, resolver, user_config)
        .process(talk_message(...)) -> AgentResponse      # success: result is what `read_talk_answer` returned
    talk_message(user_id, account_id, slug, setting, language, bricks, talk, project_type) -> AgentMessage
    read_talk_answer(data) -> dict                        ValueError for any other shape
    RESPONSE_SCHEMA
    create_coaching_talk_reader_agent(...) -> CoachingTalkReaderAgent

In: one user message of three parts, the language, the lines of the bricks and the numbered talk, as the caller wrote
them. The system part is the agent's Firestore prompt (`COGNITIVE_PROCESS_…` and `OUTPUT_FORMAT_COACHING_TALK_READER`).
Out: `{"bricks": [{"id", "mark", "covers", "missing", "quotes": [{"m", "text", "shows", "copied"}]}]}`, an empty list
when the talk shows nothing. The shape is enforced here, whatever the model was told: an answer in which any entry is not
this shape is refused whole, never read in part. Whether an id is on the list and a quote is in its message is for the
code that stores the marks to check.

**The call** is `CoachingOneCall`'s (`infrastructure/coaching_one_call.py`): the project's own execution setting, no other
model, the cost recorded as the project's `talk_read`, an answer that cannot be read asked for again and then failed.

Never routed: no intent, no manifest entry, not registered with the coordinator;
`UserAgentFactory.build_coaching_talk_reader_agent` builds one per call.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Final, List, Optional, Sequence, Tuple

from ..domain.agent import AgentConfig, AgentIntent, AgentMessage, AgentResponse
from ..domain.project import ProjectExecutionSetting
from ..domain.project_spend import ProjectBillingTag, ProjectSpendKind
from ..infrastructure.agent_config import COACHING_TALK_READER
from ..infrastructure.coaching_one_call import CoachingOneCall, OneCallFailure, project_billing_tag
from ..ports.llm_port import AgentExecutionContext
from ..ports.prompt_builder_port import PromptBuilderPort
from .base_agent import BaseAgent

if TYPE_CHECKING:
    from ..domain.config_resolution import EffectiveConfig
    from ..infrastructure.task_execution_resolver import TaskExecutionResolver

AGENT_TYPE = "coaching_talk_reader"
TALK_PROMPT_UNAVAILABLE = "TALK_PROMPT_UNAVAILABLE"
TALK_INVALID_OUTPUT = "TALK_INVALID_OUTPUT"

BRICKS: Final[str] = "bricks"
MARKS: Final[Tuple[str, ...]] = ("right", "wrong", "doubtful")
COVERS: Final[Tuple[str, ...]] = ("whole", "part")
SHOWS: Final[Tuple[str, ...]] = ("right", "wrong")
ENTRY_FIELDS: Final[Tuple[str, ...]] = ("id", "mark", "covers", "missing", "quotes")
QUOTE_FIELDS: Final[Tuple[str, ...]] = ("m", "text", "shows", "copied")


def _object(properties: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(properties)}


RESPONSE_SCHEMA: Final[Dict[str, Any]] = _object({BRICKS: {"type": "array", "items": _object({
    "id": {"type": "string", "description": "The brick's id as the list gives it."},
    "mark": {"type": "string", "enum": list(MARKS)},
    "covers": {"type": "string", "enum": list(COVERS)},
    "missing": {"type": "string", "description": "The main corner not seen yet; empty when whole."},
    "quotes": {"type": "array", "items": _object({
        "m": {"type": "integer", "description": "The number of the message the words stand in."},
        "text": {"type": "string", "description": "The learner's exact words, mistakes included."},
        "shows": {"type": "string", "enum": list(SHOWS)},
        "copied": {"type": "boolean"},
    })},
})}})


def read_talk_answer(data: Any) -> Dict[str, Any]:
    """The answer, checked entry by entry. The error names an entry and a field, never the learner's words."""
    if not isinstance(data, dict) or set(data) != {BRICKS} or not isinstance(data[BRICKS], list):
        raise ValueError(f"the answer is one JSON object with the single key {BRICKS}, a list")
    return {BRICKS: [_read_entry(n, item) for n, item in enumerate(data[BRICKS], start=1)]}


def _read_entry(n: int, item: Any) -> Dict[str, Any]:
    where = f"entry {n}"
    if not isinstance(item, dict) or set(item) != set(ENTRY_FIELDS):
        raise ValueError(f"{where} is an object with exactly the fields {', '.join(ENTRY_FIELDS)}")
    if not isinstance(item["id"], str) or not item["id"].strip():
        raise ValueError(f"{where} holds no text in id")
    for field, allowed in (("mark", MARKS), ("covers", COVERS)):
        if item[field] not in allowed:
            raise ValueError(f"{where}: {field} is one of {', '.join(allowed)}")
    if not isinstance(item["missing"], str):
        raise ValueError(f"{where}: missing is a string, empty when whole")
    if not isinstance(item["quotes"], list):
        raise ValueError(f"{where}: quotes is a list")
    quotes: List[Dict[str, Any]] = [_read_quote(f"{where}, quote {k}", q) for k, q in enumerate(item["quotes"], start=1)]
    return {"id": item["id"].strip(), "mark": item["mark"], "covers": item["covers"],
            "missing": item["missing"].strip(), "quotes": quotes}


def _read_quote(where: str, quote: Any) -> Dict[str, Any]:
    if not isinstance(quote, dict) or set(quote) != set(QUOTE_FIELDS):
        raise ValueError(f"{where} is an object with exactly the fields {', '.join(QUOTE_FIELDS)}")
    if type(quote["m"]) is not int:     # bool is an int and no message number
        raise ValueError(f"{where}: m is the message's number")
    if not isinstance(quote["text"], str) or not quote["text"].strip():
        raise ValueError(f"{where} holds no text in text")
    if quote["shows"] not in SHOWS:
        raise ValueError(f"{where}: shows is one of {', '.join(SHOWS)}")
    if not isinstance(quote["copied"], bool):
        raise ValueError(f"{where}: copied is true or false")
    return {f: quote[f] for f in QUOTE_FIELDS}


class CoachingTalkReaderAgent(BaseAgent):
    """The reading's call; see the module docstring."""

    def __init__(self, config: AgentConfig, execution_context: AgentExecutionContext,
                 prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver",
                 user_config: "EffectiveConfig") -> None:
        super().__init__(config)
        self._call = CoachingOneCall(
            prompt_builder=prompt_builder, resolver=resolver, user_config=user_config, prompt_agent_type=AGENT_TYPE,
            log_name="CoachingTalkReader", prompt_unavailable=TALK_PROMPT_UNAVAILABLE,
            invalid_output=TALK_INVALID_OUTPUT,
            max_tokens=COACHING_TALK_READER.max_tokens, call_timeout_s=COACHING_TALK_READER.call_timeout_s,
            max_parse_retries=COACHING_TALK_READER.max_parse_retries, read_answer=read_talk_answer,
            response_schema=RESPONSE_SCHEMA)
        self._set_execution_context(execution_context)   # breaker accounting

    async def can_handle(self, message: AgentMessage) -> bool:
        return bool(message.payload.get("text")) and bool(message.context.get("user_id"))

    async def execute(self, message: AgentMessage) -> AgentResponse:
        """One reading. A prompt or an answer that cannot be used returns a failure whose error starts with a
        `TALK_*` code; a provider error propagates to `process()`."""
        slug = str(message.payload.get("slug"))
        self._on_agent_start(f"talk read {slug}")
        try:
            found, tokens = await self._call.ask(
                self._call_llm, slug, message.payload["setting"], message.payload["project_type"],
                str(message.payload["text"]))
        except OneCallFailure as e:
            self._on_agent_error(e)
            return AgentResponse.failure(task_id=message.task_id, agent_id=self.agent_id, error=str(e))
        self._on_agent_success(len(found[BRICKS]), tokens)
        return AgentResponse.success(task_id=message.task_id, agent_id=self.agent_id, result=found,
                                     metadata={"tokens": tokens})

    def _project_billing_tag(self, message: AgentMessage) -> Optional[ProjectBillingTag]:
        return project_billing_tag(message, ProjectSpendKind.TALK_READ)

    async def _instruction(self) -> str:
        return await self._call.instruction()


def talk_message(user_id: str, account_id: str, slug: str, setting: ProjectExecutionSetting, language: str,
                 bricks: Sequence[str], talk: str, project_type: Optional[str] = None, note: str = "") -> AgentMessage:
    """The message the reading task sends: the project, its execution setting and type as read now, and the reader's
    input; `note`: what the type says of this talk alone, before it. The task asks again by itself, so the call makes no transient retry of its own."""
    text = "\n\n".join((f"The language: {language}", "\n".join(("# The bricks", *bricks)), *([note] if note else []), f"# The talk\n{talk}"))
    return AgentMessage.create(
        sender="coaching_talk_read_task", recipient=f"{AGENT_TYPE}_agent_{user_id}", intent=AgentIntent.QUERY,
        payload={"slug": slug, "setting": setting, "project_type": project_type, "text": text},
        context={"user_id": user_id, "account_id": account_id, "suppress_transient_retry": True})


def create_coaching_talk_reader_agent(*, user_id: str, execution_context: AgentExecutionContext,
                                      prompt_builder: PromptBuilderPort, resolver: "TaskExecutionResolver",
                                      user_config: "EffectiveConfig") -> CoachingTalkReaderAgent:
    """A reader for one user's reading, billed under its own id."""
    config = AgentConfig(
        agent_id=f"{AGENT_TYPE}_agent_{user_id}", agent_type=AGENT_TYPE, llm_model=execution_context.model_name,
        timeout_ms=COACHING_TALK_READER.timeout_ms, capabilities=["coaching_talk_read"],
        metadata={"description": "The reading of a finished coaching sitting", "user_id": user_id})
    return CoachingTalkReaderAgent(config=config, execution_context=execution_context, prompt_builder=prompt_builder,
                                   resolver=resolver, user_config=user_config)
