"""MongoDB connection and index management."""

from __future__ import annotations

import logging
import os
from functools import lru_cache

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection, AsyncIOMotorDatabase
from pymongo import DESCENDING


logger = logging.getLogger(__name__)


class MongoDBConfigError(RuntimeError):
    """Raised when MongoDB configuration is missing or invalid."""


@lru_cache(maxsize=1)
def get_mongodb_settings() -> dict[str, str]:
    """Read MongoDB settings from .env."""
    load_dotenv()
    settings = {
        "mongodb_uri": os.getenv("MONGODB_URI", "").strip(),
        "database_name": os.getenv("DATABASE_NAME", "").strip(),
        "collection_name": os.getenv("COLLECTION_NAME", "").strip(),
    }
    missing = [key.upper() for key, value in settings.items() if not value]
    if missing:
        raise MongoDBConfigError(
            f"Missing MongoDB configuration value(s): {', '.join(missing)}"
        )
    return settings


@lru_cache(maxsize=1)
def get_mongodb_client() -> AsyncIOMotorClient:
    """Return the shared async MongoDB client."""
    settings = get_mongodb_settings()
    return AsyncIOMotorClient(settings["mongodb_uri"])


def get_database() -> AsyncIOMotorDatabase:
    """Return the configured MongoDB database."""
    settings = get_mongodb_settings()
    return get_mongodb_client()[settings["database_name"]]


def get_candidate_collection() -> AsyncIOMotorCollection:
    """Return the configured candidates collection."""
    settings = get_mongodb_settings()
    return get_database()[settings["collection_name"]]


async def init_mongodb() -> None:
    """Validate MongoDB connectivity and create required indexes."""
    collection = get_candidate_collection()
    await get_mongodb_client().admin.command("ping")
    await collection.create_index("message_id", unique=True)
    await collection.create_index([("overall_score", DESCENDING)])
    await collection.create_index("role")
    logger.info("MongoDB initialized and candidate indexes are ready.")


async def close_mongodb() -> None:
    """Close the shared MongoDB client."""
    client = get_mongodb_client()
    client.close()
    get_mongodb_client.cache_clear()
    logger.info("MongoDB client closed.")
