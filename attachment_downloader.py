"""Download supported resume attachments from Gmail messages."""

from __future__ import annotations

import base64
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from googleapiclient.discovery import Resource
from googleapiclient.errors import HttpError


SUPPORTED_ATTACHMENT_EXTENSIONS = {".pdf", ".docx", ".jpg", ".jpeg", ".png"}
logger = logging.getLogger(__name__)


class AttachmentDownloadError(RuntimeError):
    """Raised when Gmail attachment download fails."""


def _safe_filename(filename: str) -> str:
    """Return a filename safe for local temporary storage."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")
    return cleaned or "attachment"


def _walk_parts(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten Gmail MIME payload parts recursively."""
    parts: list[dict[str, Any]] = []
    for part in payload.get("parts", []) or []:
        parts.append(part)
        parts.extend(_walk_parts(part))
    return parts


def _decode_attachment_data(data: str) -> bytes:
    """Decode Gmail base64url attachment data."""
    return base64.urlsafe_b64decode(data.encode("utf-8"))


def get_temp_attachment_dir() -> Path:
    """Return the configured temporary attachment directory."""
    load_dotenv()
    configured = os.getenv("ATTACHMENT_TEMP_DIR")
    if configured:
        path = Path(configured).expanduser().resolve()
    else:
        path = Path(tempfile.gettempdir()) / "resume_ai_gmail_attachments"
    path.mkdir(parents=True, exist_ok=True)
    return path


def download_supported_attachments(
    service: Resource,
    message: dict[str, Any],
    output_dir: str | Path | None = None,
) -> list[Path]:
    """Download supported PDF, DOCX, JPG, JPEG, and PNG attachments."""
    message_id = str(message["id"])
    target_dir = Path(output_dir) if output_dir else get_temp_attachment_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    downloaded_paths: list[Path] = []
    parts = _walk_parts(message.get("payload", {}))

    for part in parts:
        filename = part.get("filename") or ""
        suffix = Path(filename).suffix.lower()
        body = part.get("body", {}) or {}
        attachment_id = body.get("attachmentId")

        if not filename or suffix not in SUPPORTED_ATTACHMENT_EXTENSIONS or not attachment_id:
            continue

        safe_name = _safe_filename(filename)
        target_path = target_dir / f"{message_id}_{safe_name}"

        try:
            attachment = (
                service.users()
                .messages()
                .attachments()
                .get(userId="me", messageId=message_id, id=attachment_id)
                .execute()
            )
        except HttpError as exc:
            raise AttachmentDownloadError(
                f"Failed to download attachment '{filename}' from message {message_id}: {exc}"
            ) from exc

        data = attachment.get("data")
        if not data:
            logger.warning("Attachment %s in message %s has no data", filename, message_id)
            continue

        target_path.write_bytes(_decode_attachment_data(data))
        downloaded_paths.append(target_path)
        logger.info("Downloaded Gmail attachment to %s", target_path)

    return downloaded_paths
