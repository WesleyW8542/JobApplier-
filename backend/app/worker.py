"""Background worker: ``python -m app.worker`` from the backend virtual environment.

It runs on the same machine as the browser and the user's AI CLI logins (D3). One loop:
heartbeat, recover crashed tasks, schedule due discovery and reports, then claim and run one
task.
Ctrl+C stops it after the current task. ``--once`` runs until the queue is empty and exits.
"""

import argparse
import logging
import os
import secrets
import signal
import time

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.crypto import SecretBox, load_key
from app.core.db import build_engine, build_sessionmaker
from app.core.logging import configure_logging
from app.services.ai.router import AIRouter
from app.services.automation import queue, service
from app.services.automation.tasks import HANDLERS, TaskError, WorkerContext
from app.services.credentials.vault import CredentialVault
from app.services.documents.storage import LocalFileStorage
from app.services.recruitment import service as recruitment
from app.services.reports import service as reports

logger = logging.getLogger("app.worker")
TICK_SECONDS = 30
RECOVER_SECONDS = 60


def run_one(ctx: WorkerContext, make_session: sessionmaker[Session]) -> bool:
    """Claim and run one task. Returns False when nothing was due."""
    if ctx.settings.automation_paused:
        return False
    with make_session() as db:
        task = queue.claim(db, ctx.settings.worker_lease_seconds)
        if task is None:
            return False
        handler = HANDLERS.get(task.kind)
        logger.info(
            "task started id=%s kind=%s user_id=%s attempt=%d",
            task.id,
            task.kind,
            task.user_id,
            task.attempts,
        )
        try:
            if handler is None:
                raise TaskError("Unknown task type.", retry=False)
            result = handler(ctx, db, task)
        except TaskError as exc:
            db.rollback()
            queue.fail(db, task, str(exc), retry=exc.retry)
            logger.info("task failed id=%s kind=%s retry=%s", task.id, task.kind, exc.retry)
        except Exception:
            # Unexpected bug: keep the details in the log (redacted), show a generic message.
            db.rollback()
            logger.exception("task crashed id=%s kind=%s", task.id, task.kind)
            queue.fail(db, task, "Something went wrong. It will be retried.", retry=True)
        else:
            queue.complete(db, task, result)
            logger.info("task finished id=%s kind=%s", task.id, task.kind)
        return True


def run_pending(ctx: WorkerContext, make_session: sessionmaker[Session], limit: int = 100) -> int:
    ran = 0
    while ran < limit and run_one(ctx, make_session):
        ran += 1
    return ran


def build_context(settings: Settings) -> WorkerContext:
    return WorkerContext(
        settings=settings,
        ai_router=AIRouter(settings, SecretBox(load_key(settings))),
        storage=LocalFileStorage(settings.storage_dir),
        vault=CredentialVault(settings),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="JobApplier background worker")
    parser.add_argument("--once", action="store_true", help="run due tasks, then exit")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    make_session = build_sessionmaker(build_engine(settings.database_url))
    ctx = build_context(settings)
    worker_id = f"{os.getpid()}-{secrets.token_hex(4)}"
    stopping = False

    def stop(*_args: object) -> None:
        nonlocal stopping
        stopping = True
        logger.info("worker stopping after the current task")

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    logger.info("worker started id=%s paused=%s", worker_id, settings.automation_paused)

    last_tick = last_recover = 0.0
    while not stopping:
        with make_session() as db:
            service.heartbeat(db, worker_id)
            if time.monotonic() - last_recover >= RECOVER_SECONDS:
                queue.recover_expired(db)
                last_recover = time.monotonic()
            if time.monotonic() - last_tick >= TICK_SECONDS and not settings.automation_paused:
                service.tick(db)
                reports.tick(db)
                recruitment.tick(db)
                last_tick = time.monotonic()
        if run_one(ctx, make_session):
            continue
        if args.once:
            break
        time.sleep(settings.worker_poll_seconds)
    logger.info("worker stopped id=%s", worker_id)


if __name__ == "__main__":
    main()
