"""Send selection notification emails via the Gmail API."""

from __future__ import annotations

import base64
import logging
import os
from email.mime.text import MIMEText
from typing import Any

from dotenv import load_dotenv
from gmail_service import GmailServiceError, get_gmail_service

logger = logging.getLogger(__name__)

def _build_selection_email(candidate_name: str, candidate_email: str, job_title: str) -> MIMEText:
    """Build a MIME message notifying the candidate of selection."""
    load_dotenv()
    sender = os.getenv("SENDER_EMAIL", "me")

    body = (
        f"Dear {candidate_name},\n\n"
        f"Congratulations! We are pleased to inform you that after reviewing "
        f"your resume for the \"{job_title}\" position, you have been selected "
        f"to proceed to the next round of our recruitment process.\n\n"
        f"Our team was impressed with your qualifications and experience. "
        f"We will be reaching out shortly with further details regarding the "
        f"next steps.\n\n"
        f"If you have any questions in the meantime, please do not hesitate "
        f"to reply to this email.\n\n"
        f"Best regards,\n"
        f"The Recruitment Team"
    )

    message = MIMEText(body)
    message["to"] = candidate_email
    message["from"] = sender
    message["subject"] = f"Selected for Next Round – {job_title}"
    return message


def send_selection_email(
    candidate_name: str,
    candidate_email: str,
    job_title: str,
) -> dict[str, Any]:
    """Send a selection notification email and return the API response."""
    mime_message = _build_selection_email(candidate_name, candidate_email, job_title)
    raw = base64.urlsafe_b64encode(mime_message.as_bytes()).decode()

    try:
        service = get_gmail_service()
        sent = (
            service.users()
            .messages()
            .send(userId="me", body={"raw": raw})
            .execute()
        )
        logger.info(
            "Selection email sent to %s (message id: %s)",
            candidate_email,
            sent.get("id"),
        )
        return sent
    except Exception as exc:
        raise GmailServiceError(f"Failed to send selection email to {candidate_email}: {exc}") from exc


def notify_if_selected(
    parsed_resume: dict[str, Any],
    score: dict[str, Any],
    job_title: str,
) -> bool:
    """Send a selection email if the candidate's overall score meets the threshold.

    Returns True if an email was sent, False otherwise.
    """
    candidate_name = parsed_resume.get("name", "").strip()
    candidate_email = parsed_resume.get("email", "").strip()

    if not candidate_email:
        logger.warning(
            "Candidate '%s' has no email address in the resume; skipping notification.",
            candidate_name or "Unknown",
        )
        return False

    if not candidate_name:
        candidate_name = "Applicant"

    try:
        send_selection_email(candidate_name, candidate_email, job_title)
        return True
    except GmailServiceError:
        logger.exception(
            "Failed to send selection email to %s (%s).",
            candidate_name,
            candidate_email,
        )
        return False
