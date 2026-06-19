"""FastAPI application for Gmail-backed resume processing with manager dashboard."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

os.environ["FLAGS_use_mkldnn"] = "0"
os.environ["FLAGS_use_onednn"] = "0"
os.environ["FLAGS_enable_pir_api"] = "0"
os.environ["FLAGS_enable_pir_in_executor"] = "0"

from fastapi import FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from database import MongoDBConfigError, close_mongodb, init_mongodb
from email_processor import (
    configure_logging,
    download_message_attachments,
    fetch_unread_messages,
    init_gmail_context,
    mark_gmail_message_done,
    mark_gmail_message_wrong,
)
from pipeline import ResumeProcessingError, process_resume
from roles import get_all_roles, get_role_keys
from schemas import (
    CandidateListResponse,
    CandidateResponse,
    DeleteCandidateResponse,
)
from services.email_service import (
    EmailConfigError,
    EmailSendError,
    get_email_status,
    send_decision_email,
)
from services.mongodb_service import (
    CandidateNotFoundError,
    CandidatePersistenceError,
    delete_candidate,
    filter_candidates_by_score,
    get_all_candidates,
    get_candidate,
    get_candidates_by_role,
    get_top_candidates,
    insert_processing_record,
    search_candidates_by_skill,
    update_decision,
    update_to_failed,
    update_to_processed,
)


POLL_SECONDS = 30
MAX_GMAIL_RESULTS = 10
SUPPORTED_UPLOAD_EXTENSIONS = {".pdf", ".docx"}

logger = logging.getLogger(__name__)

processed_results: list[dict[str, Any]] = []
results_lock = asyncio.Lock()
gmail_lock = asyncio.Lock()


def _safe_upload_filename(filename: str) -> str:
    """Return a local-safe upload filename while preserving the extension."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")
    return cleaned or f"resume_{uuid4().hex}"


async def _run_gmail_processing(trigger: str) -> dict[str, Any]:
    """Run one Gmail polling pass with status lifecycle tracking."""
    if gmail_lock.locked():
        logger.info("Skipping %s Gmail trigger because another pass is running", trigger)
        return {
            "status": "skipped",
            "message": "Gmail processing is already running.",
            "processed_count": 0,
            "results": [],
        }

    async with gmail_lock:
        logger.info("Starting Gmail processing trigger=%s", trigger)

        try:
            service, label_id = await asyncio.to_thread(
                init_gmail_context,
            )
            messages = await asyncio.to_thread(
                fetch_unread_messages, service, MAX_GMAIL_RESULTS,
            )
        except Exception as exc:
            logger.exception("Gmail fetch failed during %s trigger: %s", trigger, exc)
            raise

        logger.info("Found %s candidate Gmail message(s)", len(messages))
        results: list[dict[str, Any]] = []

        for msg_ref in messages:
            message_id = str(msg_ref["id"])
            logger.info("Processing Gmail message %s", message_id)

            inserted = await insert_processing_record(message_id)
            if not inserted:
                logger.info("Skipping already-known message_id=%s", message_id)
                await asyncio.to_thread(
                    mark_gmail_message_done, service, message_id, label_id,
                )
                continue

            try:
                attachment_paths = await asyncio.to_thread(
                    download_message_attachments, service, message_id,
                )
                if not attachment_paths:
                    await update_to_failed(message_id, "No supported attachments found")
                    await asyncio.to_thread(mark_gmail_message_wrong, service, message_id)
                    continue

                last_result: dict[str, Any] | None = None
                for path in attachment_paths:
                    logger.info("Processing attachment: %s", path)
                    try:
                        last_result = await asyncio.to_thread(
                            process_resume, str(path),
                        )
                    finally:
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            logger.warning("Failed to remove temp attachment: %s", path)

                saved = await update_to_processed(message_id, last_result or {})
                if saved:
                    async with results_lock:
                        processed_results.append(saved)
                    results.append(saved)

                await asyncio.to_thread(
                    mark_gmail_message_done, service, message_id, label_id,
                )
                logger.info("Successfully processed message_id=%s", message_id)

            except Exception as exc:
                logger.exception("Failed to process message %s: %s", message_id, exc)
                await update_to_failed(message_id, str(exc))
                await asyncio.to_thread(mark_gmail_message_wrong, service, message_id)

        logger.info(
            "Finished Gmail processing trigger=%s processed_count=%s",
            trigger,
            len(results),
        )
        return {
            "status": "completed",
            "processed_count": len(results),
            "results": results,
        }


async def _gmail_watcher() -> None:
    """Poll Gmail forever in the background."""
    logger.info("Gmail watcher started. Polling every %s seconds.", POLL_SECONDS)
    while True:
        try:
            await _run_gmail_processing(trigger="background")
        except asyncio.CancelledError:
            logger.info("Gmail watcher cancelled.")
            raise
        except Exception as exc:
            logger.exception("Gmail watcher iteration failed: %s", exc)

        await asyncio.sleep(POLL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start and stop background Gmail polling with the FastAPI server."""
    configure_logging()
    try:
        await init_mongodb()
    except MongoDBConfigError as exc:
        logger.exception("MongoDB configuration error: %s", exc)
        raise
    except Exception as exc:
        logger.exception("MongoDB initialization failed: %s", exc)
        raise

    watcher_task = asyncio.create_task(_gmail_watcher())
    app.state.gmail_watcher_task = watcher_task

    try:
        yield
    finally:
        watcher_task.cancel()
        try:
            await watcher_task
        except asyncio.CancelledError:
            logger.info("Gmail watcher stopped.")
        await close_mongodb()


app = FastAPI(
    title="Resume AI API",
    description="FastAPI service for Gmail polling, resume processing, and manager dashboard.",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

static_dir = Path(__file__).parent / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir), html=True), name="static")


@app.exception_handler(ResumeProcessingError)
async def resume_processing_exception_handler(
    _request,
    exc: ResumeProcessingError,
) -> JSONResponse:
    """Return clean API errors for known pipeline failures."""
    logger.exception("Resume processing failed: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": str(exc)},
    )


@app.get("/")
async def health() -> dict[str, Any]:
    """Return server health and background watcher state."""
    watcher_task = getattr(app.state, "gmail_watcher_task", None)
    return {
        "status": "ok",
        "service": "resume-ai",
        "gmail_watcher_running": bool(watcher_task and not watcher_task.done()),
        "stored_results": len(processed_results),
    }


@app.get("/results")
async def get_results() -> dict[str, Any]:
    """Return all processed resumes stored in memory."""
    async with results_lock:
        return {
            "count": len(processed_results),
            "results": list(processed_results),
        }


@app.get("/candidates", response_model=CandidateListResponse)
async def list_candidates() -> dict[str, Any]:
    """Return all persisted candidates."""
    try:
        candidates = await get_all_candidates()
        return {"count": len(candidates), "candidates": candidates}
    except Exception as exc:
        logger.exception("Failed to fetch candidates: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch candidates.",
        ) from exc


@app.get("/candidate/{id}", response_model=CandidateResponse)
async def read_candidate(id: str) -> dict[str, Any]:
    """Return one persisted candidate."""
    try:
        return await get_candidate(id)
    except CandidateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Failed to fetch candidate id=%s: %s", id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch candidate.",
        ) from exc


@app.get("/candidates/top", response_model=CandidateListResponse)
async def list_top_candidates(limit: int = Query(default=10, ge=1, le=100)) -> dict[str, Any]:
    """Return top candidates by overall score."""
    try:
        candidates = await get_top_candidates(limit=limit)
        return {"count": len(candidates), "candidates": candidates}
    except Exception as exc:
        logger.exception("Failed to fetch top candidates: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch top candidates.",
        ) from exc


@app.get("/candidates/search", response_model=CandidateListResponse)
async def search_candidates(skill: str = Query(..., min_length=1)) -> dict[str, Any]:
    """Search candidates by skill."""
    try:
        candidates = await search_candidates_by_skill(skill.strip())
        return {"count": len(candidates), "candidates": candidates}
    except Exception as exc:
        logger.exception("Failed to search candidates by skill=%s: %s", skill, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to search candidates.",
        ) from exc


@app.get("/roles")
async def list_roles() -> dict[str, Any]:
    """Return all available roles with their titles and skills."""
    return {"roles": get_all_roles()}


@app.get("/candidates/role/{role_key}", response_model=CandidateListResponse)
async def list_candidates_by_role(role_key: str) -> dict[str, Any]:
    """Return all candidates for a specific technology/role."""
    if role_key not in get_role_keys():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown role '{role_key}'. Use GET /roles to see valid role keys.",
        )
    try:
        candidates = await get_candidates_by_role(role_key)
        return {"count": len(candidates), "candidates": candidates}
    except Exception as exc:
        logger.exception("Failed to fetch candidates for role=%s: %s", role_key, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch candidates by role.",
        ) from exc


@app.get("/candidates/filter", response_model=CandidateListResponse)
async def filter_candidates(min_score: int = Query(default=75, ge=0, le=100)) -> dict[str, Any]:
    """Return candidates with overall scores above a threshold."""
    try:
        candidates = await filter_candidates_by_score(min_score=min_score)
        return {"count": len(candidates), "candidates": candidates}
    except Exception as exc:
        logger.exception("Failed to filter candidates by min_score=%s: %s", min_score, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to filter candidates.",
        ) from exc


@app.delete("/candidate/{id}", response_model=DeleteCandidateResponse)
async def remove_candidate(id: str) -> dict[str, Any]:
    """Delete one persisted candidate."""
    try:
        deleted = await delete_candidate(id)
        return {"status": "deleted", "deleted": deleted, "id": id}
    except CandidateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Failed to delete candidate id=%s: %s", id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete candidate.",
        ) from exc


@app.post("/process-email")
async def process_email() -> dict[str, Any]:
    """Manually trigger one Gmail processing pass."""
    try:
        return await _run_gmail_processing(trigger="manual")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gmail processing failed: {exc}",
        ) from exc


@app.post("/process-resume")
async def process_uploaded_resume(
    file: UploadFile = File(...),
    role: str = Query(default="", description="Role key (e.g. 'python_developer'). Auto-detected if empty."),
) -> dict[str, Any]:
    """Process one uploaded PDF or DOCX resume through the pipeline."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in SUPPORTED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Upload a PDF or DOCX resume.",
        )

    if role and role not in get_role_keys():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown role '{role}'. Use GET /roles to see valid role keys.",
        )

    upload_id = f"upload:{uuid4().hex}"
    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        temp_dir = tempfile.TemporaryDirectory()
        safe_filename = _safe_upload_filename(file.filename or f"resume{suffix}")
        temp_path = Path(temp_dir.name) / safe_filename
        with temp_path.open("wb") as temp_file:
            shutil.copyfileobj(file.file, temp_file)

        await insert_processing_record(upload_id)

        try:
            result = await asyncio.to_thread(process_resume, temp_path, role)
            saved = await update_to_processed(upload_id, result)
            return {"status": "completed", "result": saved or result}

        except ResumeProcessingError as exc:
            await update_to_failed(upload_id, str(exc))
            raise
        except Exception as exc:
            await update_to_failed(upload_id, str(exc))
            logger.exception("Uploaded resume processing failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Uploaded resume processing failed: {exc}",
            ) from exc
    finally:
        await file.close()
        if temp_dir:
            temp_dir.cleanup()


@app.post("/candidate/{candidate_id}/shortlist")
async def shortlist_candidate(candidate_id: str) -> dict[str, Any]:
    """Manager shortlists a candidate - updates decision and sends shortlist email."""
    try:
        await update_decision(candidate_id, "shortlisted")
        result = await send_decision_email(candidate_id, "shortlisted")
        return {"status": "shortlisted", "email_result": result}
    except CandidateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EmailConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"SMTP configuration error: {exc}",
        ) from exc
    except EmailSendError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("Failed to shortlist candidate id=%s: %s", candidate_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to shortlist candidate.",
        ) from exc


@app.post("/candidate/{candidate_id}/reject")
async def reject_candidate(candidate_id: str) -> dict[str, Any]:
    """Manager rejects a candidate - updates decision and sends rejection email."""
    try:
        await update_decision(candidate_id, "rejected")
        result = await send_decision_email(candidate_id, "rejected")
        return {"status": "rejected", "email_result": result}
    except CandidateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EmailConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"SMTP configuration error: {exc}",
        ) from exc
    except EmailSendError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("Failed to reject candidate id=%s: %s", candidate_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to reject candidate.",
        ) from exc


@app.get("/email-status")
async def email_status() -> dict[str, Any]:
    """Return email delivery status for all candidates."""
    try:
        statuses = await get_email_status()
        return {"count": len(statuses), "candidates": statuses}
    except Exception as exc:
        logger.exception("Failed to fetch email status: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch email status.",
        ) from exc
