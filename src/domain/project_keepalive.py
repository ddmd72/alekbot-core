"""The project cache keep-alive (docs/04_solution_strategy/decisions/project_cache_keepalive.md; PROJECT_CHANNELS_RFC
§5.4): its `/worker` task type, payload, Cloud Tasks dedup key, the chain's deadline and the answers of its runner. Pure:
stdlib and pydantic only.

Why it exists. A project turn reads its history from the provider's prompt cache and writes only its new tail; after a
pause longer than the cache's lifetime the next turn writes the whole prefix again (system, tools, history). A request
that READS the cached prefix refreshes its lifetime (Claude's 1-hour entries, OpenAI's 30-minute ones), for about 5% of
the input price per token. So after a turn the talk may go on from (the owner's, or a run that posted something they may
answer) the keep-alive pings: one request that re-sends that turn's prefix, shortly before the cache would expire, again at the same interval for as many pings as the turn's cache
schedule holds (`project_cache_schedule`: the rule the idle fold's delay comes from too), and never past the chain's
deadline (the owner turn's time plus `CHAIN_SPAN`, a backstop). The interval is the provider's own
(`LLMPort.cache_keepalive_s`, carried by the request frame); a provider with none gets no ping.

One concept, several public names (the payload, its key, the answers), waived on purpose from the one-public-class
rule, as `project_fold_task_keys` does.

Public interface:
    KEEPALIVE_TASK, KEEPALIVE_DEADLINE_S, CHAIN_SPAN, KEEPALIVE_*  failure codes of the ping agent
    KeepaliveStatus, KeepalivePing (.first(...), .from_payload(body), .has_next(), .next(), .dedup_key(),
                                    .to_payload())
    is_cache_miss(read, written, uncached) -> bool
"""
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, Final, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .project import is_valid_slug, project_record_id
from .project_cache_schedule import CACHE_WINDOW_S, cache_ttl_s, project_cache_schedule

KEEPALIVE_TASK: Final[str] = "project_keepalive"
# One read of a cached prefix: seconds, not minutes. Far below the Cloud Tasks default; set so a stuck call is cut.
KEEPALIVE_DEADLINE_S: Final[int] = 300
# The window after the last owner turn the chain keeps the cache warm in (owner decision 2026-12-03: "2 hours of pause
# covers 99 percent of the cases"; `project_cache_schedule.CACHE_WINDOW_S`). The schedule ends the chain inside it; the
# deadline is the backstop: no ping is sent after it.
CHAIN_SPAN: Final[timedelta] = timedelta(seconds=CACHE_WINDOW_S)

# Why the ping agent sent nothing: the start of its failed response's error, as the fold's codes are.
KEEPALIVE_NO_PROJECT = "keepalive_no_project"
KEEPALIVE_NO_FRAME = "keepalive_no_frame"          # no frame, or the frame is not the payload's owner turn's
KEEPALIVE_STALE_FRAME = "keepalive_stale_frame"    # the frame's provider or model is not the project's now, or no key
KEEPALIVE_TURN_MISSING = "keepalive_turn_missing"  # the owner turn is no longer in the session (a cut ran)


class KeepaliveStatus(str, Enum):
    """The answer of one delivery, logged on the one `[ProjectKeepalive]` line. Every one but `PINGED` sent nothing."""
    PINGED = "pinged"
    DISABLED = "disabled"                # the kill switch `PROJECT_CACHE_KEEPALIVE` is off
    USER_INACTIVE = "user_inactive"      # no profile, an inactive one, or one without an account
    NO_PROJECT = "no_project"
    ARCHIVED = "archived"                # the owner closed the project
    UNBOUND = "unbound"                  # the project has no channel
    SUPERSEDED = "superseded"            # a later owner turn is stored or under way: it schedules its own pings
    STALE_GENERATION = "stale_generation"   # a fold cut the session: the system prompt changed
    STALE_FRAME = "stale_frame"          # the model or provider changed, or the frame is not this turn's
    LONG_TURN_ACTIVE = "long_turn_active"   # a long turn runs: the next turn's tools differ (`cancel_long_turn`)
    PAST_DEADLINE = "past_deadline"
    FAILED = "failed"                    # the ping call failed; the chain ends
    MISSED = "missed"                    # the ping read less than it wrote: the prefix was gone; the chain ends


class KeepalivePing(BaseModel):
    """The payload of one ping (`/worker` body without `task_type`). `seq` is the turn the chain belongs to and
    `generation` the session generation it ran in; `provider` and `model` the frame's; `interval_s` the provider's
    keep-alive interval; `deadline` the epoch second after which no ping is sent; `ping` the index in the chain, from 1.
    Never the generation's provenance key: it stays inside the system."""
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1)
    slug: str
    generation: int = Field(ge=0)
    seq: int = Field(ge=1)
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    interval_s: int = Field(gt=0)
    deadline: int = Field(gt=0)
    ping: int = Field(ge=1)

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str) -> str:
        if not is_valid_slug(value):
            raise ValueError(f"invalid project slug: {value!r}")
        return value

    @classmethod
    def first(cls, *, user_id: str, slug: str, generation: int, seq: int, provider: str, model: str,
              interval_s: int, turn_at: datetime) -> "KeepalivePing":
        """The first ping of the chain of the owner turn stored at `turn_at`."""
        at = turn_at if turn_at.tzinfo is not None else turn_at.replace(tzinfo=timezone.utc)
        return cls(user_id=user_id, slug=slug, generation=generation, seq=seq, provider=provider, model=model,
                   interval_s=interval_s, deadline=int((at + CHAIN_SPAN).timestamp()), ping=1)

    @classmethod
    def from_payload(cls, body: Mapping[str, Any]) -> Optional["KeepalivePing"]:
        """The ping of a `/worker` body (its `task_type` envelope key left out); None when the body is malformed."""
        try:
            return cls.model_validate({k: v for k, v in body.items() if k != "task_type"})
        except ValidationError:
            return None

    def due_before_deadline(self, now: datetime) -> bool:
        """True when a ping sent `interval_s` after `now` still falls before the deadline."""
        return now.timestamp() + self.interval_s <= self.deadline

    def past_deadline(self, now: datetime) -> bool:
        return now.timestamp() > self.deadline

    def has_next(self) -> bool:
        """True when the owner turn's cache schedule (`project_cache_schedule`, keep-alive on) holds a ping after this
        one: the same rule that sets the idle fold's delay, so the chain ends where the fold expects the cache warm."""
        schedule = project_cache_schedule(cache_ttl_s(self.interval_s), self.interval_s, keepalive_on=True)
        return self.ping < len(schedule.ping_offsets_s)

    def next(self) -> "KeepalivePing":
        return self.model_copy(update={"ping": self.ping + 1})

    def dedup_key(self) -> str:
        """`project_keepalive:<record>:<generation>:<seq>:<ping>`: one task per ping of one owner turn's chain, so a
        redelivered ping does not enqueue its successor twice. Names dedupe only for about an hour
        (`decisions/worker_task_dedup.md`); the deadline bounds the chain whatever a name does."""
        return f"{KEEPALIVE_TASK}:{project_record_id(self.user_id, self.slug)}:{self.generation}:{self.seq}:{self.ping}"

    def to_payload(self) -> Dict[str, Any]:
        return self.model_dump(mode="json")


def is_cache_miss(read: int, written: int, uncached: int) -> bool:
    """True when a ping read no more of its prompt from the cache than it wrote or sent uncached: the prefix was not
    there (expired, or the request no longer matches it). A hit reads the whole history and writes at most the turn's
    anchor block."""
    return read <= written + uncached
