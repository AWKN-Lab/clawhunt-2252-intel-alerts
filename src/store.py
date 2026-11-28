"""Intel alert store (in-memory sample; production swaps in SQLAlchemy)."""
from __future__ import annotations

from datetime import date

from .models import IntelAlert


class AlertStore:
    def __init__(self) -> None:
        self.alerts: list[IntelAlert] = []
        self._delivered: set[tuple[str, str]] = set()  # (manager_id, item_id)
        self._seq = 0

    def next_id(self) -> str:
        self._seq += 1
        return "alert-fict-%03d" % self._seq

    def add(self, alert: IntelAlert) -> None:
        self.alerts.append(alert)
        for item in alert.items:
            self._delivered.add((alert.manager_id, item.item_id))

    def mark_item_delivered(self, manager_id: str, item_id: str) -> None:
        self._delivered.add((manager_id, item_id))

    def has_delivered(self, manager_id: str, item_id: str) -> bool:
        return (manager_id, item_id) in self._delivered

    def find_today_summary(self, manager_id: str, day: date) -> IntelAlert | None:
        for alert in self.alerts:
            if alert.manager_id == manager_id and alert.day == day:
                return alert
        return None

    def get(self, alert_id: str) -> IntelAlert | None:
        for alert in self.alerts:
            if alert.alert_id == alert_id:
                return alert
        return None
