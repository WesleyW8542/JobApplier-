from fastapi import APIRouter

from app.api.routes import auth, documents, profile, system

api_router = APIRouter()
api_router.include_router(system.router, tags=["system"])
api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(profile.router, tags=["profile"])
api_router.include_router(documents.router, tags=["documents"])
