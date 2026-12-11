"""Candidate profile persistence. Every function is scoped by ``user_id``."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.profile import CandidateProfile, Education, Experience, Project
from app.services.profile.schemas import ProfileIn, ProfileOut

_SCALAR_FIELDS = [
    "full_name", "email", "phone", "location", "linkedin_url", "github_url", "website_url",
    "work_authorization", "requires_sponsorship", "skills", "certifications", "languages",
    "preferred_locations", "employment_types", "salary_expectation", "min_hourly_pay",
    "availability",
]


def _items(db: Session, model: type, user_id: uuid.UUID) -> list:
    return list(
        db.scalars(select(model).where(model.user_id == user_id).order_by(model.position))
    )


def get_profile(db: Session, user_id: uuid.UUID) -> ProfileOut:
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    scalars = {f: getattr(profile, f) for f in _SCALAR_FIELDS} if profile else {}
    return ProfileOut.model_validate(
        {
            **scalars,
            "education": _items(db, Education, user_id),
            "experiences": _items(db, Experience, user_id),
            "projects": _items(db, Project, user_id),
        }
    )


def replace_profile(db: Session, user_id: uuid.UUID, data: ProfileIn) -> ProfileOut:
    """Replace the whole profile in one transaction.

    Child rows are deleted and re-inserted for *this user only*. Client-supplied IDs
    are never used, so one user can't overwrite another user's rows.
    """
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    if profile is None:
        profile = CandidateProfile(user_id=user_id)
        db.add(profile)
    for field in _SCALAR_FIELDS:
        value = getattr(data, field)
        setattr(profile, field, value.value if hasattr(value, "value") else value)

    for model, items in (
        (Education, data.education),
        (Experience, data.experiences),
        (Project, data.projects),
    ):
        db.execute(delete(model).where(model.user_id == user_id))
        db.add_all(
            model(user_id=user_id, position=i, **item.model_dump())
            for i, item in enumerate(items)
        )

    db.commit()
    return get_profile(db, user_id)
