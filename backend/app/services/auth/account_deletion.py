"""Delete an account and everything it owns.

Every private table cascades from ``users``, so one delete removes profile, documents,
knowledge, matches, applications, vault rows, mailbox tokens, reports and tasks. The
user's wrapped vault key goes with it, which also leaves any stray ciphertext unreadable.
Gmail grants are revoked first (best effort); Microsoft offers no token revocation
endpoint, so the stored tokens are simply deleted. Files are removed after the commit.
"""

import logging
import uuid

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.email import EmailConnection
from app.models.user import User
from app.services.credentials.vault import CredentialVault, VaultUnavailable
from app.services.documents.storage import FileStorage
from app.services.email import connections, oauth

logger = logging.getLogger(__name__)


def delete_account(
    db: Session,
    vault: CredentialVault,
    storage: FileStorage,
    client: httpx.Client,
    user_id: uuid.UUID,
) -> None:
    providers = db.scalars(
        select(EmailConnection.provider).where(EmailConnection.user_id == user_id)
    ).all()
    for provider in providers:
        try:
            connections.disconnect(db, vault, client, user_id, provider)
        except (oauth.OAuthError, VaultUnavailable, connections.ConnectionNotFound):
            db.rollback()  # the cascade below still removes the stored tokens
    keys = db.scalars(select(Document.storage_key).where(Document.user_id == user_id)).all()
    db.execute(delete(User).where(User.id == user_id))
    db.commit()
    for key in keys:
        try:
            storage.delete(key)
        except OSError:
            logger.warning("document file could not be removed user_id=%s", user_id)
    logger.info("account deleted user_id=%s", user_id)
