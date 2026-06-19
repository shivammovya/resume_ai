"""Pydantic schemas for candidate persistence API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CandidateInfo(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""


class ResumeScore(BaseModel):
    overall_score: int = 0
    skills_score: int = 0
    experience_score: int = 0
    education_score: int = 0
    certification_score: int = 0
    strengths: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    summary: str = ""


class CandidateResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    message_id: str = ""
    role: str = ""
    candidate: CandidateInfo = Field(default_factory=CandidateInfo)
    parsed_resume: dict[str, Any] = Field(default_factory=dict)
    score: ResumeScore = Field(default_factory=ResumeScore)
    overall_score: int = 0
    skills_score: int = 0
    experience_score: int = 0
    education_score: int = 0
    certification_score: int = 0
    strengths: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    summary: str = ""
    resume_file_path: str = ""
    output_path: str = ""
    email: str = ""
    status: str = "processing"
    decision: str = "pending"
    email_sent: bool = False
    email_sent_at: str | None = None
    error_message: str | None = None
    timestamp: datetime | str = ""


class CandidateListResponse(BaseModel):
    count: int
    candidates: list[CandidateResponse]


class DeleteCandidateResponse(BaseModel):
    status: str
    deleted: bool
    id: str


class EmailSendResponse(BaseModel):
    candidate_id: str
    status: str
    email: str = ""
    shortlisted: bool = False
    overall_score: int = 0
    email_sent_at: str | None = None


class EmailBulkResponse(BaseModel):
    total_processed: int
    sent: int
    failed: int
    results: list[EmailSendResponse]
    errors: list[dict[str, Any]] = Field(default_factory=list)


class EmailStatusItem(BaseModel):
    candidate_id: str
    name: str = ""
    email: str = ""
    overall_score: int = 0
    shortlisted: bool = False
    status: str = ""
    email_sent: bool = False
    email_sent_at: str | None = None


class EmailStatusResponse(BaseModel):
    count: int
    candidates: list[EmailStatusItem]
