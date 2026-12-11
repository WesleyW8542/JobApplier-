from fastapi import APIRouter, HTTPException, Request, Response

from app.api.deps import AuthDep, DbDep, RecentAuthDep
from app.services.authentication import service
from app.services.credentials.service import AccountConflict
from app.services.credentials.vault import VaultUnavailable

router = APIRouter(prefix="/portal")


@router.get("/practice")
def status(ctx: AuthDep, db: DbDep) -> service.PracticeOut:
    return service.read(db, ctx.user.id)


@router.post("/practice")
def run(
    body: service.PracticeIn,
    request: Request,
    response: Response,
    ctx: RecentAuthDep,
    db: DbDep,
) -> service.PracticeOut:
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return service.run(
            db,
            request.app.state.vault,
            request.app.state.practice_portals,
            ctx.user.id,
            body,
        )
    except (AccountConflict, VaultUnavailable) as exc:
        raise HTTPException(409, str(exc)) from exc
