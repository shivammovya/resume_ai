"""Process resume attachments arriving in Gmail."""

from __future__ import annotations

import argparse
import logging
import os
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from attachment_downloader import AttachmentDownloadError, download_supported_attachments
from gmail_service import (
    GmailServiceError,
    get_gmail_service,
    get_message,
    get_or_create_label_id,
    list_candidate_messages,
    mark_message_processed,
    mark_message_wrong_mail,
)
from pipeline import ResumeProcessingError, process_resume


LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Configure console and optional file logging."""
    load_dotenv()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format=LOG_FORMAT)
    log_file = os.getenv("LOG_FILE")
    if log_file:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logging.getLogger().addHandler(file_handler)


def load_job_description() -> str:
    """Load the job description from .env text or a file path."""
    load_dotenv()
    direct_value = os.getenv("JOB_DESCRIPTION", "").strip()
    if direct_value:
        return direct_value

    job_description_file = os.getenv("JOB_DESCRIPTION_FILE", "").strip()
    if job_description_file:
        path = Path(job_description_file).expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"JOB_DESCRIPTION_FILE does not exist: {path}")
        return path.read_text(encoding="utf-8").strip()

    raise ValueError("Set JOB_DESCRIPTION or JOB_DESCRIPTION_FILE in .env.")


def init_gmail_context() -> tuple[Any, str]:
    """Set up Gmail service and processed label for processing."""
    configure_logging()
    service = get_gmail_service()
    processed_label_id = get_or_create_label_id(service)
    return service, processed_label_id


def fetch_unread_messages(service: Any, max_results: int = 10) -> list[dict[str, Any]]:
    """Return unread Gmail message references."""
    return list_candidate_messages(service, max_results=max_results)


def download_message_attachments(service: Any, message_id: str) -> list[Path]:
    """Download supported attachments for one Gmail message."""
    message = get_message(service, message_id)
    return download_supported_attachments(service, message)


def mark_gmail_message_done(service: Any, message_id: str, processed_label_id: str) -> None:
    """Mark a Gmail message as processed (remove UNREAD, add Processed label)."""
    mark_message_processed(service, message_id, processed_label_id)


def mark_gmail_message_wrong(service: Any, message_id: str) -> None:
    """Mark a Gmail message as wrong mail (remove UNREAD, add Wrong Mail label)."""
    mark_message_wrong_mail(service, message_id)


def process_gmail_resumes(max_results: int = 10) -> list[dict[str, Any]]:
    """Find Gmail resume attachments, process them, and mark successful emails."""
    configure_logging()
    service = get_gmail_service()
    processed_label_id = get_or_create_label_id(service)
    messages = list_candidate_messages(service, max_results=max_results)

    logger.info("Found %s candidate Gmail message(s)", len(messages))
    results: list[dict[str, Any]] = []

    for message_ref in messages:
        message_id = str(message_ref["id"])
        logger.info("Processing Gmail message %s", message_id)

        try:
            message = get_message(service, message_id)
            attachment_paths = download_supported_attachments(service, message)
            if not attachment_paths:
                logger.info("No supported attachments found in message %s", message_id)
                continue

            message_results: list[dict[str, Any]] = []
            for attachment_path in attachment_paths:
                logger.info("Sending attachment through resume pipeline: %s", attachment_path)
                try:
                    result = process_resume(attachment_path)
                    message_results.append(result)
                    results.append({"message_id": message_id, **result})
                finally:
                    try:
                        attachment_path.unlink(missing_ok=True)
                    except OSError:
                        logger.warning("Failed to remove temp attachment: %s", attachment_path)

            mark_message_processed(service, message_id, processed_label_id)
            logger.info(
                "Successfully processed message %s with %s attachment(s)",
                message_id,
                len(message_results),
            )

        except (AttachmentDownloadError, GmailServiceError, ResumeProcessingError) as exc:
            logger.exception("Failed to process Gmail message %s: %s", message_id, exc)
        except Exception as exc:
            logger.exception("Unexpected error for Gmail message %s: %s", message_id, exc)

    return results


def main() -> None:
    """Run the Gmail resume processor from the command line."""
    parser = argparse.ArgumentParser(description="Process resume attachments from Gmail.")
    parser.add_argument("--max-results", type=int, default=10, help="Maximum emails to scan.")
    parser.add_argument(
        "--poll-seconds",
        type=int,
        default=0,
        help="Poll Gmail forever every N seconds. Use 0 to run once.",
    )
    args = parser.parse_args()

    if args.poll_seconds > 0:
        while True:
            results = process_gmail_resumes(max_results=args.max_results)
            logger.info("Completed poll. Successful attachments: %s", len(results))
            time.sleep(args.poll_seconds)

    results = process_gmail_resumes(max_results=args.max_results)
    logger.info("Completed Gmail resume processing. Successful attachments: %s", len(results))


if __name__ == "__main__":
    main()
