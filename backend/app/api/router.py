from fastapi import APIRouter

from app.api.routes import (
    ai,
    answers,
    applications,
    auth,
    automation,
    clarifications,
    credentials,
    documents,
    email,
    jobs,
    knowledge,
    matches,
    portal,
    profile,
    recruitment,
    reports,
    system,
)

api_router = APIRouter()
api_router.include_router(system.router, tags=["system"])
api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(profile.router, tags=["profile"])
api_router.include_router(documents.router, tags=["documents"])
api_router.include_router(knowledge.router, tags=["knowledge"])
api_router.include_router(answers.router, tags=["answers"])
api_router.include_router(ai.router, tags=["ai"])
api_router.include_router(jobs.router, tags=["jobs"])
api_router.include_router(matches.router, tags=["matches"])
api_router.include_router(applications.router, tags=["applications"])
api_router.include_router(clarifications.router, tags=["clarifications"])
api_router.include_router(credentials.router, tags=["credentials"])
api_router.include_router(email.router, tags=["email"])
api_router.include_router(portal.router, tags=["portal"])
api_router.include_router(automation.router, tags=["automation"])
api_router.include_router(reports.router, tags=["reports"])
api_router.include_router(recruitment.router, tags=["recruitment"])
