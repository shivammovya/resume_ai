"""Async persistence helpers for processed resume candidates."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from database import get_candidate_collection


logger = logging.getLogger(__name__)


class CandidateNotFoundError(RuntimeError):
    """Raised when a candidate document cannot be found."""


class CandidatePersistenceError(RuntimeError):
    """Raised when candidate persistence fails."""


def _serialize_candidate(document: dict[str, Any]) -> dict[str, Any]:
    """Convert MongoDB-specific values into API-safe JSON values."""
    serialized = dict(document)
    serialized["id"] = str(serialized.pop("_id"))
    for key in ("timestamp", "email_sent_at"):
        value = serialized.get(key)
        if isinstance(value, datetime):
            serialized[key] = value.isoformat()
    return serialized


def _object_id(candidate_id: str) -> ObjectId:
    if not ObjectId.is_valid(candidate_id):
        raise CandidateNotFoundError(f"Candidate not found: {candidate_id}")
    return ObjectId(candidate_id)


def build_candidate_document(result: dict[str, Any]) -> dict[str, Any]:
    """Build the MongoDB candidate document from an existing pipeline result."""
    parsed_resume = result.get("parsed_resume") or {}
    score = result.get("score") or {}
    message_id = str(result.get("message_id") or result.get("upload_id") or "")
    if not message_id:
        message_id = f"manual:{result.get('source_file', '')}:{result.get('uploaded_at', '')}"

    return {
        "message_id": message_id,
        "role": result.get("role", ""),
        "candidate": {
            "name": parsed_resume.get("name", ""),
            "email": parsed_resume.get("email", ""),
            "phone": parsed_resume.get("phone", ""),
        },
        "parsed_resume": parsed_resume,
        "score": score,
        "overall_score": score.get("overall_score", 0),
        "skills_score": score.get("skills_score", 0),
        "experience_score": score.get("experience_score", 0),
        "education_score": score.get("education_score", 0),
        "certification_score": score.get("certification_score", 0),
        "strengths": score.get("strengths", []) or [],
        "missing_skills": score.get("missing_skills", []) or [],
        "summary": score.get("summary", "") or "",
        "resume_file_path": result.get("resume_file_path")
        or result.get("source_path")
        or result.get("source_file", ""),
        "output_path": result.get("output_path", ""),
        "email": parsed_resume.get("email", ""),
        "status": "processed",
        "decision": "pending",
        "email_sent": False,
        "email_sent_at": None,
        "error_message": None,
        "timestamp": datetime.now(timezone.utc),
    }


async def save_processed_resume(result: dict[str, Any]) -> dict[str, Any] | None:
    """Save a processed resume unless a document with the same message_id exists."""
    collection = get_candidate_collection()
    document = build_candidate_document(result)

    try:
        insert_result = await collection.insert_one(document)
        document["_id"] = insert_result.inserted_id
        logger.info("Saved candidate message_id=%s to MongoDB", document["message_id"])
        return _serialize_candidate(document)
    except DuplicateKeyError:
        logger.info(
            "Skipped duplicate candidate insertion for message_id=%s",
            document["message_id"],
        )
        return None
    except PyMongoError as exc:
        logger.exception("Failed to save candidate message_id=%s: %s", document["message_id"], exc)
        raise CandidatePersistenceError(str(exc)) from exc


async def insert_processing_record(message_id: str) -> bool:
    """Insert a placeholder document when a new Gmail message is detected.

    Returns True if inserted, False if a document with this message_id already exists.
    """
    collection = get_candidate_collection()
    try:
        await collection.insert_one({
            "message_id": message_id,
            "status": "processing",
            "email_sent": False,
            "email_sent_at": None,
            "error_message": None,
            "timestamp": datetime.now(timezone.utc),
        })
        logger.info("Inserted processing record for message_id=%s", message_id)
        return True
    except DuplicateKeyError:
        logger.info("Document already exists for message_id=%s, skipping", message_id)
        return False
    except PyMongoError as exc:
        logger.exception(
            "Failed to insert processing record for message_id=%s: %s",
            message_id, exc,
        )
        raise CandidatePersistenceError(str(exc)) from exc


MIN_SCORE_THRESHOLD = 80


async def update_to_processed(message_id: str, result: dict[str, Any]) -> dict[str, Any] | None:
    """Update a processing record to 'processed' with full candidate data."""
    collection = get_candidate_collection()
    parsed_resume = result.get("parsed_resume") or {}
    score = result.get("score") or {}

    overall_score = score.get("overall_score", 0)
    if overall_score < MIN_SCORE_THRESHOLD:
        logger.info(
            "Discarding candidate message_id=%s with overall_score=%s (below %s)",
            message_id, overall_score, MIN_SCORE_THRESHOLD,
        )
        try:
            await collection.delete_one({"message_id": message_id})
        except PyMongoError:
            logger.exception("Failed to remove low-score placeholder for message_id=%s", message_id)
        return None

    update_fields = {
        "status": "processed",
        "error_message": None,
        "role": result.get("role", ""),
        "candidate": {
            "name": parsed_resume.get("name", ""),
            "email": parsed_resume.get("email", ""),
            "phone": parsed_resume.get("phone", ""),
        },
        "parsed_resume": parsed_resume,
        "score": score,
        "overall_score": score.get("overall_score", 0),
        "skills_score": score.get("skills_score", 0),
        "experience_score": score.get("experience_score", 0),
        "education_score": score.get("education_score", 0),
        "certification_score": score.get("certification_score", 0),
        "strengths": score.get("strengths", []) or [],
        "missing_skills": score.get("missing_skills", []) or [],
        "summary": score.get("summary", "") or "",
        "resume_file_path": (
            result.get("resume_file_path")
            or result.get("source_path")
            or result.get("source_file", "")
        ),
        "output_path": result.get("output_path", ""),
        "email": parsed_resume.get("email", ""),
        "decision": "pending",
    }

    try:
        updated = await collection.find_one_and_update(
            {"message_id": message_id},
            {"$set": update_fields},
            return_document=ReturnDocument.AFTER,
        )
        if updated:
            logger.info("Updated message_id=%s to status=processed", message_id)
            return _serialize_candidate(updated)
        logger.warning("No document found for message_id=%s to update", message_id)
        return None
    except PyMongoError as exc:
        logger.exception(
            "Failed to update message_id=%s to processed: %s", message_id, exc,
        )
        raise CandidatePersistenceError(str(exc)) from exc


async def update_to_failed(message_id: str, error_message: str) -> None:
    """Mark a processing record as 'failed' with an error description."""
    collection = get_candidate_collection()
    try:
        await collection.update_one(
            {"message_id": message_id},
            {"$set": {"status": "failed", "error_message": error_message}},
        )
        logger.info("Updated message_id=%s to status=failed: %s", message_id, error_message)
    except PyMongoError as exc:
        logger.exception(
            "Failed to update message_id=%s to failed: %s", message_id, exc,
        )


async def get_all_candidates() -> list[dict[str, Any]]:
    """Return all candidates sorted by newest first."""
    collection = get_candidate_collection()
    cursor = collection.find({}).sort("timestamp", -1)
    return [_serialize_candidate(document) async for document in cursor]


async def get_candidate(candidate_id: str) -> dict[str, Any]:
    """Return one candidate by MongoDB id."""
    collection = get_candidate_collection()
    document = await collection.find_one({"_id": _object_id(candidate_id)})
    if not document:
        raise CandidateNotFoundError(f"Candidate not found: {candidate_id}")
    return _serialize_candidate(document)


async def get_top_candidates(limit: int = 10) -> list[dict[str, Any]]:
    """Return top candidates sorted by overall score descending."""
    collection = get_candidate_collection()
    cursor = collection.find({}).sort("overall_score", -1).limit(max(1, limit))
    return [_serialize_candidate(document) async for document in cursor]


async def search_candidates_by_skill(skill: str) -> list[dict[str, Any]]:
    """Find candidates whose parsed skills contain the requested skill."""
    collection = get_candidate_collection()
    cursor = collection.find({"parsed_resume.skills": {"$regex": re.escape(skill), "$options": "i"}}).sort(
        "overall_score",
        -1,
    )
    return [_serialize_candidate(document) async for document in cursor]


async def filter_candidates_by_score(min_score: int) -> list[dict[str, Any]]:
    """Return candidates with overall_score greater than or equal to min_score."""
    collection = get_candidate_collection()
    cursor = collection.find({"overall_score": {"$gte": min_score}}).sort("overall_score", -1)
    return [_serialize_candidate(document) async for document in cursor]


async def get_candidates_by_role(role: str) -> list[dict[str, Any]]:
    """Return all candidates for a specific role, sorted by score descending."""
    collection = get_candidate_collection()
    cursor = collection.find({"role": role}).sort("overall_score", -1)
    return [_serialize_candidate(document) async for document in cursor]


async def update_decision(candidate_id: str, decision: str) -> dict[str, Any]:
    """Update candidate decision to 'shortlisted' or 'rejected' and reset email_sent."""
    collection = get_candidate_collection()
    oid = _object_id(candidate_id)
    try:
        updated = await collection.find_one_and_update(
            {"_id": oid},
            {"$set": {"decision": decision, "email_sent": False, "email_sent_at": None}},
            return_document=ReturnDocument.AFTER,
        )
        if not updated:
            raise CandidateNotFoundError(f"Candidate not found: {candidate_id}")
        logger.info("Updated candidate id=%s decision=%s", candidate_id, decision)
        return _serialize_candidate(updated)
    except PyMongoError as exc:
        logger.exception("Failed to update decision for candidate id=%s: %s", candidate_id, exc)
        raise CandidatePersistenceError(str(exc)) from exc


async def delete_candidate(candidate_id: str) -> bool:
    """Delete one candidate by MongoDB id."""
    collection = get_candidate_collection()
    result = await collection.delete_one({"_id": _object_id(candidate_id)})
    if result.deleted_count == 0:
        raise CandidateNotFoundError(f"Candidate not found: {candidate_id}")
    logger.info("Deleted candidate id=%s", candidate_id)
    return True
