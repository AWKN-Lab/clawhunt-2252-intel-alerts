"""Alert generation, merging, dedup and scheduling (S5-INTEL-030).

Rules implemented here (all covered by tests/test_intel_alerts.py):
- only matches with score >= 85 (high_relevance) and status suggested or
  confirmed generate alerts;
- one manager's alerts for one day merge into a single summary alert
  (titles, companies, deadlines, source links);
- a deadline within 3 days is marked urgent;
- the same item is alerted to the same manager only once;
- approvals after 18:00 are sent at 09:00 the next day;
- recipients are employee accounts only (see notifications.py).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from .models import Account, AlertItem, IntelAlert, Match
from .notifications import StaffNotificationStub
from .store import AlertStore

HIGH_RELEVANCE_SCORE = 85
APPROVED_STATUSES = ("suggested", "confirmed")
CUTOFF_HOUR = 18
NEXT_DAY_SEND_HOUR = 9
URGENT_WITHIN_DAYS = 3


def is_high_relevance(match: Match) -> bool:
    return match.score >= HIGH_RELEVANCE_SCORE and match.status in APPROVED_STATUSES


def is_urgent(deadline: date, today: date) -> bool:
    delta = (deadline - today).days
    return 0 <= delta <= URGENT_WITHIN_DAYS


def next_send_time(approved_at: datetime) -> datetime:
    """Approvals at/after 18:00 go out at 09:00 the next day, else at once."""
    if approved_at.hour >= CUTOFF_HOUR:
        next_day = approved_at.date() + timedelta(days=1)
        return datetime.combine(next_day, time(NEXT_DAY_SEND_HOUR, 0))
    return approved_at


def resolve_recipients(manager_id: str) -> list[Account]:
    """Manager's staff account. Only employee accounts are ever returned."""
    return [Account(account_id="emp-" + manager_id,
                     account_type="employee",
                     name="manager " + manager_id)]


def process_approval(match: Match, approved_at: datetime,
                     store: AlertStore,
                     notifier: StaffNotificationStub) -> IntelAlert | None:
    """Generate (or merge into) the day's summary alert for one approval.

    Returns the summary alert, or None when the match is not alertable.
    A repeat trigger of an already-alerted item returns the existing
    summary alert without creating a duplicate.
    """
    if not is_high_relevance(match):
        return None
    if store.has_delivered(match.manager_id, match.item_id):
        return store.find_today_summary(match.manager_id, approved_at.date())
    item = AlertItem(
        item_id=match.item_id,
        title=match.title,
        company=match.company,
        deadline=match.deadline,
        source_url=match.source_url,
        urgent=is_urgent(match.deadline, approved_at.date()),
    )
    summary = store.find_today_summary(match.manager_id, approved_at.date())
    created = summary is None
    if summary is None:
        summary = IntelAlert(
            alert_id=store.next_id(),
            manager_id=match.manager_id,
            day=approved_at.date(),
            scheduled_send_at=next_send_time(approved_at),
            recipients=resolve_recipients(match.manager_id),
        )
        summary.items.append(item)
        store.add(summary)
    else:
        summary.items.append(item)
        store.mark_item_delivered(match.manager_id, match.item_id)
    # Only a newly created summary is sent at once; merging a later item
    # into an already-sent summary updates the stored summary, it does
    # not send a second notification for the same day.
    if (created and summary.scheduled_send_at is not None
            and summary.scheduled_send_at <= approved_at):
        notifier.send(summary, summary.recipients)
        summary.sent_at = approved_at
        summary.status = "unread"
    return summary


def mark_read(store: AlertStore, alert_id: str, viewer_manager_id: str) -> bool:
    """Mark an alert read after the manager views it. Only the owner may."""
    alert = store.get(alert_id)
    if alert is None or alert.manager_id != viewer_manager_id:
        return False
    if alert.status == "unread":
        alert.status = "read"
        return True
    return False
