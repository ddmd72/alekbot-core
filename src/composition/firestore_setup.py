"""The main service's Firestore client: the emulator or the cloud database named by the environment config, with its
connection (OAuth) warmed up during startup, not on the first user request. A failed warmup is logged, never fatal."""
from typing import Any, Mapping

from ..utils.logger import logger


async def open_firestore(config: Mapping[str, Any]):
    """The `firestore.AsyncClient` for `config` (`ENVIRONMENT_CONFIG`, `GOOGLE_CLOUD_PROJECT`), warmed up."""
    from google.cloud import firestore
    env_config = config["ENVIRONMENT_CONFIG"]
    database_id = env_config.firestore_database_id     # supports a named database for a multi-region migration
    if env_config.use_emulator:
        logger.info(f"🏠 Using Firestore EMULATOR at {env_config.get_emulator_host()}")
        logger.warning("⚠️ Emulator data is EPHEMERAL - will be lost on restart!")
        db_client = firestore.AsyncClient(project="emulator-project", database=database_id)
    else:
        logger.info(f"☁️ Using Firestore CLOUD in {env_config.env.value} mode (database: {database_id})")
        db_client = firestore.AsyncClient(project=config["GOOGLE_CLOUD_PROJECT"], database=database_id)
    logger.info("🔥 Warming up Firestore connection...")
    try:
        await db_client.collection("_warmup").limit(1).get()
        logger.info("✅ Firestore connection initialized")
    except Exception as e:
        logger.warning(f"⚠️ Firestore Warmup failed (non-critical): {e}")
    return db_client
