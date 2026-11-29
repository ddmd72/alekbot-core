"""The built-in floor of the configuration resolver (CONFIG_OVERRIDE_HIERARCHY_RFC §4.2, §4.4), built from the code that
owns each default: intent availability from the agent declarations, the consolidation threshold and batch size from
the process's global consolidation settings (they differ per environment, `config.settings.consolidation_settings`).
The service container and the strip tool build it here, so both resolve over the same floor."""
from ..domain.config_resolution import BuiltInConfig
from ..domain.setting_registry import CONSOLIDATION_BATCH_SIZE, CONSOLIDATION_THRESHOLD
from ..domain.settings import ConsolidationSettings
from ..infrastructure.agent_manifest import ALL_DESCRIPTORS
from ..infrastructure.agent_registry import system_intent_defaults


def build_built_in_config(consolidation: ConsolidationSettings) -> BuiltInConfig:
    return BuiltInConfig(
        intent_access=system_intent_defaults(ALL_DESCRIPTORS),
        scalars={CONSOLIDATION_THRESHOLD.key: consolidation.threshold,
                 CONSOLIDATION_BATCH_SIZE.key: consolidation.batch_size})
