"""Email provider contract (Gmail API, Microsoft Graph, future adapters).

Adapters authenticate with official OAuth only and never see the user's mailbox
password. They return narrow, filtered results: callers ask for messages from
specific senders in a time window, never for "the whole inbox".
Message bodies are untrusted input (phishing, prompt injection).
"""

from abc import ABC, abstractmethod
from datetime import datetime

from pydantic import BaseModel


class EmailMessageSummary(BaseModel):
    provider_message_id: str
    sender: str
    sender_domain: str
    recipient: str
    subject: str
    received_at: datetime
    web_link: str | None = None  # deep link to the original message


class EmailSearch(BaseModel):
    sender_domains: list[str]
    received_after: datetime
    subject_contains: str | None = None
    max_results: int = 20


class EmailProvider(ABC):
    name: str

    @abstractmethod
    async def search(self, query: EmailSearch) -> list[EmailMessageSummary]: ...

    @abstractmethod
    async def get_body_text(self, provider_message_id: str) -> str:
        """Plain-text body for deterministic parsing. Never logged, never sent to AI raw."""

    @abstractmethod
    async def revoke(self) -> None:
        """Revoke our OAuth grant at the provider and delete stored tokens."""
