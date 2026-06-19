"""SMTP email service for sending shortlist/rejection emails to candidates."""

from __future__ import annotations

import logging
import os
import smtplib
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from bson import ObjectId
from dotenv import load_dotenv
from pymongo.errors import PyMongoError

from database import get_candidate_collection


logger = logging.getLogger(__name__)

load_dotenv()

SHORTLIST_THRESHOLD = 80


class EmailConfigError(RuntimeError):
    """Raised when SMTP configuration is missing or invalid."""


class EmailSendError(RuntimeError):
    """Raised when email delivery fails."""


def _get_smtp_settings() -> dict[str, str]:
    """Read SMTP settings from environment variables."""
    settings = {
        "smtp_host": os.getenv("SMTP_HOST", "").strip(),
        "smtp_port": os.getenv("SMTP_PORT", "587").strip(),
        "smtp_username": os.getenv("SMTP_USERNAME", "").strip(),
        "smtp_password": os.getenv("SMTP_PASSWORD", "").strip(),
        "sender_email": os.getenv("SENDER_EMAIL", "").strip(),
    }
    missing = [
        key.upper()
        for key in ("smtp_host", "smtp_username", "smtp_password", "sender_email")
        if not settings[key]
    ]
    if missing:
        raise EmailConfigError(
            f"Missing SMTP configuration value(s): {', '.join(missing)}"
        )
    return settings



def _build_shortlisted_body(candidate_name: str) -> str:
    name = candidate_name.strip() or "Candidate"
    return f"""\
<html>
<body>

<p>Dear {name},</p>

<p>
Congratulations! We are pleased to inform you that, after careful evaluation of your application,
<strong>your profile has been shortlisted</strong> for the next round of our recruitment process.
</p>

<p><strong>Important Notes:</strong></p>

<ul>
    <li>
        Please reply to this email with your preferred interview date and time in the following format:
        <br><br>
        <strong>DD-MM-YYYY HH:MM AM/PM IST</strong>
        <br>
        Example:
        <br>
        <strong>25-06-2026 03:30 PM IST</strong>
    </li>

    <li>
        Kindly ensure that there is a minimum gap of one day between the current date and your preferred interview date.
    </li>

    <li>
        Interview slots are available from <strong>Monday to Saturday, between 09:00 AM and 07:00 PM IST</strong>.
    </li>

    <li>
        If your preferred date or time slot is unavailable, we will ask you again to provide an alternative interview schedule.
    </li>

    <li>
        Interview availability provided in any other format may delay processing and could result in your application being rejected.
    </li>
</ul>

<p>
We look forward to hearing from you.
</p>

<p>
Best regards,<br>
Recruitment Team
</p>

</body>
</html>
"""



def _build_rejected_body(candidate_name: str) -> str:
    name = candidate_name.strip() or "Candidate"
    return f"""\
<html>
<body>
<p>Dear {name},</p>
<p>Thank you for taking the time to apply. After a thorough review of your application,
we regret to inform you that <strong>your profile has not been shortlisted</strong> at
this time.</p>
<p>We encourage you to continue developing your skills and welcome you to apply again
in the future. We wish you the very best in your career.</p>
<p>Best regards,<br>Recruitment Team</p>
</body>
</html>"""


def _send_smtp_email(
    recipient_email: str,
    subject: str,
    html_body: str,
    settings: dict[str, str],
) -> None:
    """Send one email via SMTP."""
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings["sender_email"]
    msg["To"] = recipient_email

    msg.attach(MIMEText(html_body, "html"))

    port = int(settings["smtp_port"])
    with smtplib.SMTP(settings["smtp_host"], port) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(settings["smtp_username"], settings["smtp_password"])
        server.sendmail(settings["sender_email"], recipient_email, msg.as_string())


async def send_decision_email(candidate_id: str, decision: str) -> dict[str, Any]:
    """Send a shortlist or rejection email based on the manager's decision."""
    collection = get_candidate_collection()

    if decision not in ("shortlisted", "rejected"):
        raise EmailSendError(f"Invalid decision: {decision}. Must be 'shortlisted' or 'rejected'.")

    if not ObjectId.is_valid(candidate_id):
        raise EmailSendError(f"Invalid candidate id: {candidate_id}")

    document = await collection.find_one({"_id": ObjectId(candidate_id)})
    if not document:
        raise EmailSendError(f"Candidate not found: {candidate_id}")

    doc_status = document.get("status", "")
    if doc_status == "failed":
        raise EmailSendError(
            f"Cannot send email to failed candidate: {candidate_id}"
        )
    if doc_status != "processed":
        raise EmailSendError(
            f"Cannot send email: candidate status is '{doc_status}', expected 'processed'"
        )

    if document.get("email_sent"):
        logger.info("Email already sent to candidate id=%s", candidate_id)
        return {
            "candidate_id": candidate_id,
            "status": "already_sent",
            "email": document.get("email", ""),
            "decision": document.get("decision", ""),
            "overall_score": document.get("overall_score", 0),
            "email_sent_at": document.get("email_sent_at", ""),
        }

    candidate_email = (
        document.get("email")
        or document.get("candidate", {}).get("email", "")
    )
    if not candidate_email:
        logger.info("Skipping candidate %s: no email address found", candidate_id)
        await collection.update_one(
            {"_id": ObjectId(candidate_id)},
            {"$set": {"email_sent": True, "email_skipped": True, "email_skip_reason": "no_email", "decision": decision}},
        )
        return {
            "candidate_id": candidate_id,
            "status": "skipped",
            "reason": "no_email",
        }

    candidate_name = document.get("candidate", {}).get("name", "")
    overall_score = document.get("overall_score", 0)

    if decision == "shortlisted":
        subject = "Congratulations! Your Profile Has Been Shortlisted"
        html_body = _build_shortlisted_body(candidate_name)
    else:
        subject = "Application Status Update"
        html_body = _build_rejected_body(candidate_name)

    try:
        settings = _get_smtp_settings()
        _send_smtp_email(candidate_email, subject, html_body, settings)
    except EmailConfigError:
        raise
    except Exception as exc:
        logger.exception(
            "Failed to send email to %s for candidate id=%s: %s",
            candidate_email, candidate_id, exc,
        )
        raise EmailSendError(f"Email delivery failed: {exc}") from exc

    now = datetime.now(timezone.utc)
    try:
        await collection.update_one(
            {"_id": ObjectId(candidate_id)},
            {"$set": {"email_sent": True, "email_sent_at": now, "decision": decision}},
        )
    except PyMongoError as exc:
        logger.exception(
            "Email sent but failed to update document for candidate id=%s: %s",
            candidate_id, exc,
        )

    logger.info(
        "Decision email sent to %s for candidate id=%s (decision=%s, score=%s)",
        candidate_email, candidate_id, decision, overall_score,
    )
    return {
        "candidate_id": candidate_id,
        "status": "sent",
        "email": candidate_email,
        "decision": decision,
        "overall_score": overall_score,
        "email_sent_at": now.isoformat(),
    }


async def get_email_status() -> list[dict[str, Any]]:
    """Return email delivery status for all candidates."""
    collection = get_candidate_collection()
    cursor = collection.find({}).sort("timestamp", -1)

    statuses: list[dict[str, Any]] = []
    async for document in cursor:
        email_sent_at = document.get("email_sent_at")
        if isinstance(email_sent_at, datetime):
            email_sent_at = email_sent_at.isoformat()

        overall_score = document.get("overall_score", 0)
        statuses.append({
            "candidate_id": str(document["_id"]),
            "name": document.get("candidate", {}).get("name", ""),
            "email": (
                document.get("email")
                or document.get("candidate", {}).get("email", "")
            ),
            "overall_score": overall_score,
            "shortlisted": overall_score >= SHORTLIST_THRESHOLD,
            "status": document.get("status", ""),
            "email_sent": document.get("email_sent", False),
            "email_sent_at": email_sent_at,
        })

    return statuses
