"""
Agent Factory Port
==================

Abstraction for on-demand agent instantiation. Used by AgentCoordinator
to lazy-create agents without depending on the composition layer.
"""

from abc import ABC, abstractmethod


class AgentFactoryPort(ABC):
    """
    Port for lazy agent creation.

    The coordinator calls this when a delegation targets a non-eager agent
    that hasn't been instantiated yet. The implementation creates the agent,
    registers it with the coordinator, and returns success/failure status.
    """

    @abstractmethod
    async def create_agent_on_demand(self, agent_type: str, user_id: str) -> bool:
        """
        Create and register a lazy agent for the given user.

        Returns True if the agent was created (or already existed).
        Returns False if the agent could not be created (missing dependencies).
        """
        ...

    async def restore_agents_for_user(self, user_id: str) -> bool:
        """
        Rebuild and register the user's eager agents when they are not registered.

        The coordinator calls this when a message is routed to a user's eager
        agent that is not registered: an eviction (a cache reset, the TTL sweep)
        unregistered the user's agents while a turn was still delegating.
        Returns True if the agents are in service afterwards. A factory that
        builds no eager agents keeps this default and returns False.
        """
        return False

    def invalidate_user_cache(self, user_id: str) -> None:
        """Drop the user's cached profile and agents in this process, so the next request rebuilds them from the
        stored profile (the administration area's "reset user cache" and the eviction effect of a setting).
        A factory that caches nothing has nothing to drop and does not implement it."""
        raise NotImplementedError

    def invalidate_user_prompt_cache(self, user_id: str) -> None:
        """Drop the user's assembled prompt templates in this process (the area's "reset user cache"); every other
        user's stay."""
        raise NotImplementedError

    def invalidate_prompt_cache(self) -> None:
        """Drop the prompt assembly caches of this process (`$admin_cache_reset`, the area's "reset prompt cache")."""
        raise NotImplementedError
