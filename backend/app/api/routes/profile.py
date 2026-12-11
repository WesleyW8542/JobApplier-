from fastapi import APIRouter

from app.api.deps import AuthDep, DbDep
from app.services.profile import service as profiles
from app.services.profile.schemas import ProfileIn, ProfileOut

router = APIRouter(prefix="/profile")


# Routes are "me"-scoped: the user ID always comes from the session, never the URL.
@router.get("", response_model=ProfileOut)
def get_my_profile(ctx: AuthDep, db: DbDep) -> ProfileOut:
    return profiles.get_profile(db, ctx.user.id)


@router.put("", response_model=ProfileOut)
def replace_my_profile(body: ProfileIn, ctx: AuthDep, db: DbDep) -> ProfileOut:
    return profiles.replace_profile(db, ctx.user.id, body)
