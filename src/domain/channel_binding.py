"""
Channel Binding — routing override for direct agent access.

A binding maps a platform channel to a specific agent, bypassing Router.
Bound channels are stateless by default: no SessionStore writes, no consolidation.
History is fetched from the platform API (Slack conversations.history).
"""

from dataclasses import dataclass
from typing import Optional


BINDING_KIND_AGENT = "agent"        # a channel bound to an agent (the default; every binding stored before projects)
BINDING_KIND_PROJECT = "project"    # a channel that is the workroom of a project (PROJECT_CHANNELS_RFC §5.1)


@dataclass(frozen=True)
class ChannelBinding:
    """Active binding of a platform channel to an agent."""
    channel_id: str         # Slack channel_id or Telegram chat_id
    agent_type: str         # maps to AgentDescriptor.agent_type
    intent: str             # primary intent for handle_delegation()
    created_by: str         # user_id who activated the binding; "" when none was stored
    # `kind` "project": the channel is a project's workroom; `project_slug` names the project and `created_by` is its
    # owner (the project session is keyed on it, never on a message's sender). `agent_type` and `intent` carry no
    # routing meaning then: a project turn goes the default way (Router, Smart).
    kind: str = BINDING_KIND_AGENT
    project_slug: Optional[str] = None

    @property
    def is_project(self) -> bool:
        return self.kind == BINDING_KIND_PROJECT and bool(self.project_slug)
