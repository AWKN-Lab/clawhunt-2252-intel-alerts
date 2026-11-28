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
    # M13: True when an update re-send of an already-sent (unread)
    # summary failed; the summary stays unread and due_summaries()
    # picks it up so a later delivery can retry the update.
    pending_update: bool = False

    @property
    def notification_id(self) -> str:
        """Stable notification identity for this summary (M12).

        A re-sent update of the same summary carries the same
        notification_id, so the station-notification endpoint
        overwrites the earlier reminder instead of posting a second
        reminder for the same summary. A fresh summary for another
        day has a different alert_id and therefore a different
        notification_id; a later item on the same day re-opens the
        day's summary (M16) instead of starting a fresh one.
        """
        return self.alert_id

    def titles(self) -> list[str]:
        return [item.title for item in self.items]
