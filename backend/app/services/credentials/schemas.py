import re
import string
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

AccountStatus = Literal["active", "needs_verification", "needs_attention", "locked"]
Company = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)]


class PasswordPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    length: int = Field(default=24, ge=8, le=128)
    symbols: str = Field(default="!@#$%^&*-_+=", max_length=32)

    @field_validator("symbols")
    @classmethod
    def printable_symbols(cls, value: str) -> str:
        if any(char not in string.punctuation for char in value):
            raise ValueError("Use ASCII punctuation for optional symbols.")
        return "".join(dict.fromkeys(value))


class AccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=253)]
    company: Company
    username: Username
    password: SecretStr | None = Field(default=None, min_length=1, max_length=1024)
    password_policy: PasswordPolicy = Field(default_factory=PasswordPolicy)

    @field_validator("domain")
    @classmethod
    def hostname(cls, value: str) -> str:
        try:
            value = value.rstrip(".").encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ValueError("Enter a valid login hostname.") from exc
        labels = value.split(".")
        if (
            len(value) > 253
            or len(labels) < 2
            or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels
            )
        ):
            raise ValueError("Enter a login hostname without a scheme, port or path.")
        return value


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: Company | None = None
    password: SecretStr | None = Field(default=None, min_length=1, max_length=1024)
    status: AccountStatus | None = None


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    domain: str
    company: str
    status: AccountStatus
    updated_at: datetime


class CredentialOut(BaseModel):
    username: str = Field(repr=False)
    password: str = Field(repr=False)


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    account_id: uuid.UUID
    action: str
    created_at: datetime


class BackupExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passphrase: SecretStr = Field(min_length=12, max_length=1024)


class CsvExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flavor: Literal["bitwarden", "generic"] = "bitwarden"
    # A plaintext export must be asked for explicitly, not just by calling the endpoint.
    acknowledge_plaintext: Literal[True]


class ImportPreviewEntry(BaseModel):
    index: int
    company: str
    domain: str
    username: str
    status: Literal["new", "duplicate", "invalid"]
    reason: str | None


class ImportPreviewOut(BaseModel):
    format: str
    entries: list[ImportPreviewEntry]


class ImportResultOut(BaseModel):
    imported: int
    skipped: int
