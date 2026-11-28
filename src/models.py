"""Data model for S5-INTEL-030 intel alerts (sample, fictional data only)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class Account:
    """A platform account. Only ``employee`` accounts may receive alerts."""

    account_id: str
    account_type: str  # "employee" or "member"
    name: str


@dataclass
class Match:
    """One approved intel match: a policy item matched to a manager."""

    item_id: str
    manager_id: str
    score: int
    status: str  # "suggested" / "confirmed" / other
    title: str
    company: str  # fictional company name, test data only
    deadline: date
    source_url: str


@dataclass
class AlertItem:
    item_id: str
    title: str
    company: str
    deadline: date
    source_url: str
    urgent: bool


@dataclass
class IntelAlert:
    alert_id: str
    manager_id: str
    day: date
    items: list[AlertItem] = field(default_factory=list)
    status: str = "scheduled"  # "scheduled" / "unread" / "read"
    scheduled_send_at: datetime | None = None
    sent_at: datetime | None = None
    recipients: list[Account] = field(default_factory=list)

    def titles(self) -> list[str]:
        return [item.title for item in self.items]
