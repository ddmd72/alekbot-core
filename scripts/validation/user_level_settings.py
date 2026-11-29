"""The model settings an eval's synthetic user pins, resolved as production resolves them (CONFIG_OVERRIDE_HIERARCHY_RFC
§5 S4) but over the user's own level only: no account, no stored SYSTEM level.

    user_level(config) -> EffectiveConfig                 one config over the production built-in floor
    resolving_user_level(users) -> effective_config        per user id, over a store whose users carry `.config`

The drive evals pin a provider or a tier on a profile of their own (`UserBotConfig`) and hand the production runners a
store serving it; the runners take the resolved settings, so the evals resolve that profile here.
"""
from functools import lru_cache
from typing import Any

from src.composition.built_in_config import build_built_in_config
from src.domain.config_resolution import BuiltInConfig, EffectiveConfig, EffectiveFor, resolve


@lru_cache(maxsize=1)
def _floor() -> BuiltInConfig:
    return build_built_in_config()


def user_level(config: Any) -> EffectiveConfig:
    return resolve(_floor(), None, config)


def resolving_user_level(users: Any) -> EffectiveFor:
    async def effective_for(user_id: str) -> EffectiveConfig:
        user = await users.get_user(user_id)
        return user_level(user.config if user is not None else None)
    return effective_for
