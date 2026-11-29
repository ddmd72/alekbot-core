"""
Building the drive specialist for one user (docs/10_rfcs/DRIVE_SPECIALIST_RFC.md §5.1, §5.5): the one place that
turns a user's config and their DriveOperations into a DriveAgent. UserAgentFactory's lazy builder calls it, and so do
the drive evals (`scripts/validation/drive_eval/`), which build the specialist over the fixture drive exactly as
production builds it over the user's.

Public interface:
    build_drive_specialist(user_id, *, context_builder, prompt_builder, user_config, model_settings, operations,
                           alert_sink, notes=None, notes_enabled=True) -> DriveAgent

`user_config` is the user's own profile (the timezone), `model_settings` the user's resolved configuration
(`EffectiveConfig`). Provider, tier and fallback come from AgentContextBuilder ("drive": claude BALANCED, failover openai
PERFORMANCE); thinking is the resolved `agent_thinking["drive"]` when set (DriveAgent applies DRIVE.thinking_effort, "medium",
otherwise). `alert_sink` is the ops sink the consolidation agent gets: it takes the one 🚨 line of a turn-cap exit
without a report. `notes` is the user's DriveNoteService (None: no note tool) and `notes_enabled` the
DRIVE_NOTES_ENABLED switch, both injected by the factory (REQ-ARCH-17). The drive state (connected, search on or off) is read by the agent through `operations.preflight`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from ..agents.drive_agent import DriveAgent
from ..domain.agent import AgentConfig
from ..infrastructure.agent_config import DRIVE
from ..infrastructure.agent_manifest import DRIVE_SPECIALIST

if TYPE_CHECKING:
    from ..domain.config_resolution import EffectiveConfig
    from ..domain.user import UserBotConfig
    from ..infrastructure.drive_operations import DriveOperations
    from ..ports.alert_sink import AlertSinkPort
    from ..services.drive_note_service import DriveNoteService


def build_drive_specialist(user_id: str, *, context_builder: Any, prompt_builder: Any, user_config: "UserBotConfig",
                           model_settings: "EffectiveConfig", operations: "DriveOperations", alert_sink: Optional["AlertSinkPort"],
                           notes: Optional["DriveNoteService"] = None, notes_enabled: bool = True) -> DriveAgent:
    return DriveAgent(
        config=AgentConfig(
            agent_id=f"{DRIVE_SPECIALIST.agent_id}_{user_id}",
            agent_type=DRIVE_SPECIALIST.agent_type,
            timeout_ms=DRIVE.timeout_ms,
            capabilities=["drive"],
        ),
        execution_context=context_builder.build(DRIVE_SPECIALIST.agent_type, model_settings),
        operations=operations,
        prompt_builder=prompt_builder,
        user_timezone=user_config.timezone,
        thinking=model_settings.agent_thinking(DRIVE_SPECIALIST.agent_type),
        alert_sink=alert_sink,
        notes=notes,
        notes_enabled=notes_enabled,
    )
