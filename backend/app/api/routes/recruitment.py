import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

from app.api.deps import AuthDep, DbDep
from app.services.email import oauth
from app.services.recruitment import service
from app.services.recruitment.schemas import (
    Category,
    DeadlineOut,
    MailboxOut,
    MessageOut,
    MessageUpdate,
    RecruitmentStatus,
    SyncOut,
    TrackingIn,
)

router = APIRouter(prefix="/recruitment")


@router.get("/status", response_model=RecruitmentStatus)
def status(ctx: AuthDep, db: DbDep) -> RecruitmentStatus:
    return RecruitmentStatus(
        mailboxes=[MailboxOut.model_validate(r) for r in service.list_connections(db, ctx.user.id)],
        unreviewed=service.unreviewed_count(db, ctx.user.id),
    )


@router.put("/tracking/{provider}", response_model=MailboxOut)
def set_tracking(provider: oauth.Provider, body: TrackingIn, ctx: AuthDep, db: DbDep):
    try:
        return service.set_tracking(db, ctx.user.id, provider, body.enabled)
    except service.NotFound as exc:
        raise HTTPException(404, "Connect this mailbox first.") from exc


@router.post("/sync", response_model=SyncOut)
def sync(request: Request, ctx: AuthDep, db: DbDep):
    """Check tracked mailboxes now (the worker also does this hourly)."""
    with httpx.Client(
        transport=getattr(request.app.state, "email_transport", None),
        timeout=15.0,
        follow_redirects=False,
    ) as client:
        return service.sync_user(db, request.app.state.vault, client, ctx.user.id).as_dict()


@router.get("/messages", response_model=list[MessageOut])
def list_messages(
    ctx: AuthDep,
    db: DbDep,
    category: Category | None = None,
    unreviewed_only: bool = False,
    application_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return service.list_messages(
        db,
        ctx.user.id,
        category=category,
        unreviewed_only=unreviewed_only,
        application_id=application_id,
        limit=limit,
        offset=offset,
    )


@router.patch("/messages/{message_id}", response_model=MessageOut)
def update_message(message_id: uuid.UUID, body: MessageUpdate, ctx: AuthDep, db: DbDep):
    try:
        return service.update_message(
            db, ctx.user.id, message_id, body.model_dump(exclude_unset=True)
        )
    except service.NotFound as exc:
        raise HTTPException(404, "Message or application not found.") from exc


@router.delete("/messages")
def clear_messages(ctx: AuthDep, db: DbDep) -> dict[str, int]:
    """Forget every stored recruitment message summary (mail stays in your mailbox)."""
    return {"deleted": service.clear_messages(db, ctx.user.id)}


@router.get("/deadlines", response_model=list[DeadlineOut])
def deadlines(ctx: AuthDep, db: DbDep, days: Annotated[int, Query(ge=1, le=90)] = 14):
    return service.upcoming_deadlines(db, ctx.user.id, days=days)
