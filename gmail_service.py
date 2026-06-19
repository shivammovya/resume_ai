"""Gmail API service helpers for resume ingestion."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import Resource, build
from googleapiclient.errors import HttpError


SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
DEFAULT_QUERY = "is:unread has:attachment"
DEFAULT_PROCESSED_LABEL = "Processed"

logger = logging.getLogger(__name__)


class GmailServiceError(RuntimeError):
    """Raised when Gmail API operations fail."""


def _env_path(name: str, default: str) -> Path:
    """Resolve a filesystem path from an environment variable."""
    return Path(os.getenv(name, default)).expanduser().resolve()


def get_gmail_service() -> Resource:
    """Authenticate and return a Gmail API service client.

    Required .env values:
        GMAIL_CREDENTIALS_FILE: OAuth client JSON downloaded from Google Cloud.
        GMAIL_TOKEN_FILE: Local token cache path.
    """
    load_dotenv()
    credentials_file = _env_path("GMAIL_CREDENTIALS_FILE", "credentials.json")
    token_file = _env_path("GMAIL_TOKEN_FILE", "token.json")

    if not credentials_file.exists():
        raise GmailServiceError(f"Gmail credentials file not found: {credentials_file}")

    creds: Credentials | None = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_file), SCOPES)
            creds = flow.run_local_server(port=0)
        token_file.parent.mkdir(parents=True, exist_ok=True)
        token_file.write_text(creds.to_json(), encoding="utf-8")

    return build("gmail", "v1", credentials=creds)


def list_candidate_messages(
    service: Resource,
    query: str | None = None,
    max_results: int = 10,
) -> list[dict[str, Any]]:
    """List Gmail messages that may contain resume attachments."""
    search_query = query or os.getenv("GMAIL_QUERY", DEFAULT_QUERY)
    try:
        response = (
            service.users()
            .messages()
            .list(userId="me", q=search_query, maxResults=max_results)
            .execute()
        )
    except HttpError as exc:
        raise GmailServiceError(f"Failed to list Gmail messages: {exc}") from exc
    return response.get("messages", [])


def get_message(service: Resource, message_id: str) -> dict[str, Any]:
    """Fetch a full Gmail message by id."""
    try:
        return (
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
    except HttpError as exc:
        raise GmailServiceError(f"Failed to fetch message {message_id}: {exc}") from exc


def get_or_create_label_id(
    service: Resource,
    label_name: str | None = None,
) -> str:
    """Return a Gmail label id, creating the label when needed."""
    name = label_name or os.getenv("GMAIL_PROCESSED_LABEL", DEFAULT_PROCESSED_LABEL)
    try:
        labels = service.users().labels().list(userId="me").execute().get("labels", [])
        for label in labels:
            if label.get("name") == name:
                return str(label["id"])

        created = (
            service.users()
            .labels()
            .create(
                userId="me",
                body={
                    "name": name,
                    "labelListVisibility": "labelShow",
                    "messageListVisibility": "show",
                },
            )
            .execute()
        )
        return str(created["id"])
    except HttpError as exc:
        raise GmailServiceError(f"Failed to get or create Gmail label '{name}': {exc}") from exc


def mark_message_processed(
    service: Resource,
    message_id: str,
    processed_label_id: str | None = None,
    move_to_processed_label: bool = True,
) -> None:
    """Mark a message as processed to avoid duplicate processing."""
    body: dict[str, list[str]] = {"removeLabelIds": ["UNREAD"]}
    if move_to_processed_label and processed_label_id:
        body["addLabelIds"] = [processed_label_id]

    try:
        service.users().messages().modify(userId="me", id=message_id, body=body).execute()
    except HttpError as exc:
        raise GmailServiceError(f"Failed to mark message {message_id} processed: {exc}") from exc

    logger.info("Marked Gmail message %s as processed", message_id)


def mark_message_wrong_mail(
    service: Resource,
    message_id: str,
    label_name: str = "Wrong Mail",
) -> None:
    """Mark a non-resume message as read and label it 'Wrong Mail'."""
    label_id = get_or_create_label_id(service, label_name=label_name)
    body: dict[str, list[str]] = {
        "removeLabelIds": ["UNREAD"],
        "addLabelIds": [label_id],
    }
    try:
        service.users().messages().modify(userId="me", id=message_id, body=body).execute()
    except HttpError as exc:
        raise GmailServiceError(f"Failed to mark message {message_id} as wrong mail: {exc}") from exc

    logger.info("Marked Gmail message %s as wrong mail", message_id)
