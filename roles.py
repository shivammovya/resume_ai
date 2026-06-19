"""Role definitions and skill configurations for resume scoring.

Skills are defined in code (not database) so they can be updated frequently
without migrations. The database only stores the role key per candidate.
"""

from __future__ import annotations

from typing import Any


ROLES: dict[str, dict[str, Any]] = {
    "python_developer": {
        "title": "Python Developer",
        "skills": ["Python", "FastAPI", "Django", "Flask", "MongoDB", "Docker"],
    },
    "ai_ml_developer": {
        "title": "AI/ML Developer",
        "skills": ["Python", "TensorFlow", "PyTorch", "Scikit-learn", "Pandas", "NumPy"],
    },
    "mern_stack_developer": {
        "title": "MERN Stack Developer",
        "skills": ["MongoDB", "Express.js", "React.js", "Node.js", "JavaScript", "REST APIs"],
    },
    "android_developer": {
        "title": "Android Developer",
        "skills": ["Kotlin", "Java", "Android SDK", "Jetpack Compose", "Firebase", "SQLite"],
    },
    "ios_developer": {
        "title": "iOS Developer",
        "skills": ["Swift", "SwiftUI", "UIKit", "Xcode", "Core Data", "REST APIs"],
    },
    "ui_ux_designer": {
        "title": "UI/UX Designer",
        "skills": ["Figma", "Adobe XD", "Sketch", "Wireframing", "Prototyping", "User Research"],
    },
}


def get_all_roles() -> dict[str, dict[str, Any]]:
    """Return all role definitions."""
    return dict(ROLES)


def get_role(role_key: str) -> dict[str, Any] | None:
    """Return a single role definition or None if not found."""
    return ROLES.get(role_key)


def get_role_keys() -> list[str]:
    """Return all valid role keys."""
    return list(ROLES.keys())


def build_job_description(role_key: str) -> str:
    """Generate a job description string from a role config for scoring."""
    role = ROLES.get(role_key)
    if not role:
        raise ValueError(f"Unknown role: {role_key}")
    skills_text = "\n".join(f"- {skill}" for skill in role["skills"])
    return f"{role['title']}\n\nRequired Skills:\n{skills_text}"


def detect_role(candidate_skills: list[str]) -> str:
    """Detect the best-matching role based on candidate's parsed skills.

    Returns the role_key with the highest skill overlap.
    Falls back to 'python_developer' if no skills or no match.
    """
    if not candidate_skills:
        return "python_developer"

    normalized_skills = {s.lower().strip() for s in candidate_skills}
    best_role = "python_developer"
    best_score = 0

    for role_key, role_config in ROLES.items():
        role_skills = {s.lower().strip() for s in role_config["skills"]}
        overlap = len(normalized_skills & role_skills)
        if overlap > best_score:
            best_score = overlap
            best_role = role_key

    return best_role
