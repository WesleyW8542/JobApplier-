from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.services.email.oauth import Provider


class ConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: Provider
    mailbox: str
    status: str
    expires_at: datetime


class ProviderOut(BaseModel):
    provider: Provider
    configured: bool
    redirect_uri: str | None = None
    connection: ConnectionOut | None


class StartOut(BaseModel):
    authorization_url: str


class DisconnectOut(BaseModel):
    provider: Provider
    revoked: bool
