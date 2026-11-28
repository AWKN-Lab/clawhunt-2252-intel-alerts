"""Intel alert store (in-memory sample; production swaps in SQLAlchemy).

Dedup keys have two states (M4):
- registered (pending): the item has been accepted into a summary, but
  the notification has not been confirmed sent yet;
- delivered: the notification was actually sent successfully, and only
  then is the key marked delivered. A failed send never writes
  delivered, so the summary stays retryable.
"""
from __future__ import annotations

from datetime import date, datetime

from .models import IntelAlert


class AlertStore:
    def __init__(self) -> None:
        self.alerts: list[IntelAlert] = []
        # (manager_id, item_id) accepted into a summary, send unconfirmed.
        self._registered: set[tuple[str, str]] = set()
        # (manager_id, item_id) actually sent successfully.
        self._delivered: set[tuple[str, str]] = set()
        self._seq = 0

    def next_id(self) -> str:
        self._seq += 1
        return "alert-fict-%03d" % self._seq

    def add(self, alert: IntelAlert) -> None:
        self.alerts.append(alert)
        for item in alert.items:
            self._registered.add((alert.manager_id, item.item_id))

    def register_item(self, manager_id: str, item_id: str) -> None:
        """Record an item as accepted into a summary (not yet delivered)."""
        self._registered.add((manager_id, item_id))

    def mark_item_delivered(self, manager_id: str, item_id: str) -> None:
        """Mark an item delivered. Call only after a successful send."""
        self._delivered.add((manager_id, item_id))

    def has_registered(self, manager_id: str, item_id: str) -> bool:
        return (manager_id, item_id) in self._registered

    def has_delivered(self, manager_id: str, item_id: str) -> bool:
        return (manager_id, item_id) in self._delivered

    def find_today_summary(self, manager_id: str, day: date) -> IntelAlert | None:
        for alert in self.alerts:
            if alert.manager_id == manager_id and alert.day == day:
                return alert
        return None

    def find_open_summary(self, manager_id: str, day: date) -> IntelAlert | None:
        """First summary for the day that is not read yet (M1).

        A read summary never absorbs new items; a later open summary for
        the same day is the merge target instead.
        """
        for alert in self.alerts:
            if (alert.manager_id == manager_id and alert.day == day
                    and alert.status != "read"):
                return alert
        return None

    def find_summary_with_item(self, manager_id: str,
                               item_id: str) -> IntelAlert | None:
        for alert in self.alerts:
            if alert.manager_id != manager_id:
                continue
            if any(item.item_id == item_id for item in alert.items):
                return alert
        return None

    def due_summaries(self, now: datetime) -> list[IntelAlert]:
        """Summaries whose send time has arrived (M10, M13).

        Scheduled summaries whose scheduled_send_at has arrived, plus
        unread summaries whose update re-send failed and is still
        pending (pending_update). A plain unread summary is never
        returned here: only a failed update is retried.
        """
        due: list[IntelAlert] = []
        for a in self.alerts:
            if (a.status == "scheduled"
                    and a.scheduled_send_at is not None
                    and a.scheduled_send_at <= now):
                due.append(a)
            elif a.pending_update:
                due.append(a)
        return due

    def get(self, alert_id: str) -> IntelAlert | None:
        for alert in self.alerts:
            if alert.alert_id == alert_id:
                return alert
        return None
