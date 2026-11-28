"""Alert generation, merging, dedup and scheduling (S5-INTEL-030).

Rules implemented here (all covered by tests/test_intel_alerts.py):
- only matches with score >= 85 (high_relevance) and status suggested or
  confirmed generate alerts;
- one manager's alerts for one day merge into a single summary alert
  (titles, companies, deadlines, source links);
- a deadline within 3 days is marked urgent;
- the same item is alerted to the same manager only once;
- approvals after 18:00 are sent at 09:00 the next day;
- recipients are employee accounts only (see notifications.py, iam.py).

Rework (M1/M2/M4/M10):
- M1 summary update: a new item merged into an already-sent but still
  unread summary re-sends the updated summary; a new item arriving
  after the summary was read re-opens the same summary (M16: AC1
  allows exactly one summary per manager-day, read or not) and
  re-sends the updated version under the same notification id, never
  silently merges into the read record and never starts a second
  summary for the same day.
- M2 mixed time bands: an evening (after 18:00) approval never merges
  into the daytime summary; it goes into the next-day 09:00 summary.
  The merge key is the scheduled-send day, not the approval day.
- M4 two-state dedup: an item is registered when accepted into a
  summary and marked delivered only after a successful send; a failed
  send leaves the summary scheduled so it can be retried.
- M10 due delivery: deliver_due(now) / run_due_deliveries(now) scans
  due scheduled summaries and actually sends them; a due summary is
  sent exactly once even if delivery is scheduled twice.
- M12 same-notification update: a re-sent update of a summary keeps
  the summary's stable notification_id (its alert_id); the
  notification stub overwrites the record under that id in place
  instead of posting a second reminder. AC1 "one summary a day"
  means exactly one summary per manager-day (M16): a read summary
  is re-opened by a later item, never replaced by a second summary.
- M13 failed-update retry: an update re-send that fails leaves the
  summary unread and flags it pending_update, so due_summaries()
  picks it up for a later retry instead of forgetting the new item.
- M14 identity re-check: deliver_due re-verifies the recipient
  through IAM before every due send; query and read take the viewer
  identity only from an authenticated AuthContext (see src/auth.py).
- M16 strict AC1: one summary per manager-day, no exception for a
  read summary. A later item re-opens the day's summary (status back
  to unread) and re-sends the updated version under the same
  notification_id; no second summary and no second notification
  record are ever created for the same manager-day.
- M17 pending-update close rule: a summary whose update re-send
  failed (pending_update) cannot be marked read. It stays unread
  until the retry succeeds and clears the flag; otherwise the retry
  would resurrect a read summary as unread. One state rule governs
  every transition: pending_update implies unread, enforced in
  mark_read(); due_summaries() trusts that invariant.
- M18 single send gate: _send_summary() is the only place that
  actually sends. It re-verifies the recipient through IAM
  immediately before every send and refreshes the cached recipients,
  so an append-to-unread re-send from process_approval() is checked
  exactly like a due send; deliver_due() no longer pre-checks
  separately. If IAM now reports a non-employee account, the send
  is refused and an unread summary is flagged pending_update for a
  later retry, exactly like any other send failure.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from .auth import AuthContext, require_authenticated_manager
from .iam import resolve_employee_account
from .models import Account, AlertItem, IntelAlert, Match
from .notifications import NonEmployeeRecipientError, StaffNotificationStub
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


def resolve_recipients(manager_id: str, iam=None) -> list[Account]:
    """Manager's staff account, resolved through the IAM lookup (M3).

    The account type comes from the IAM result, never from a
    caller-supplied value: this function takes no account type input,
    and ``Match`` carries no account type field. The ``emp-`` id is
    only the test stub's construction for a verified employee; see
    :mod:`src.iam` for the simulation boundary and the S2-IAM wiring.
    """
    return [resolve_employee_account(manager_id, iam=iam)]


def _send_summary(store: AlertStore, notifier: StaffNotificationStub,
                  summary: IntelAlert, now: datetime, iam=None) -> bool:
    """Send one summary; mark delivered only on success (M4, M13, M18).

    The single send gate (M18): the recipient identity is re-verified
    through IAM immediately before every actual send, and the cached
    recipients are refreshed from that result, so no send path can
    reuse a stale employee identity. If IAM now reports a
    non-employee account the send is refused and treated exactly like
    any other send failure: a first send that fails keeps the summary
    scheduled (M4); an update re-send of an already-sent (unread)
    summary that fails keeps the summary unread and flags it
    pending_update (M13) so due_summaries() picks it up for a later
    retry. On success the pending_update flag is cleared.
    """
    try:
        account = resolve_employee_account(summary.manager_id, iam=iam)
    except NonEmployeeRecipientError:
        if summary.status == "unread":
            summary.pending_update = True
        return False
    summary.recipients = [account]
    try:
        notifier.send(summary, summary.recipients)
    except Exception:
        if summary.status == "unread":
            summary.pending_update = True
        return False
    summary.sent_at = now
    summary.status = "unread"
    summary.pending_update = False
    for item in summary.items:
        store.mark_item_delivered(summary.manager_id, item.item_id)
    return True


def process_approval(match: Match, approved_at: datetime,
                     store: AlertStore,
                     notifier: StaffNotificationStub,
                     iam=None) -> IntelAlert | None:
    """Generate (or merge into) the day's summary alert for one approval.

    Returns the summary alert, or None when the match is not alertable.
    A repeat trigger of an already-alerted item returns the existing
    summary alert without creating a duplicate.
    """
    if not is_high_relevance(match):
        return None
    # M2: the merge key is the scheduled-send day, so an evening
    # approval lands in the next-day 09:00 summary, never in the
    # daytime summary that was already sent.
    send_at = next_send_time(approved_at)
    target_day = send_at.date()
    if (store.has_delivered(match.manager_id, match.item_id)
            or store.has_registered(match.manager_id, match.item_id)):
        return (store.find_summary_with_item(match.manager_id, match.item_id)
                or store.find_today_summary(match.manager_id, target_day))
    item = AlertItem(
        item_id=match.item_id,
        title=match.title,
        company=match.company,
        deadline=match.deadline,
        source_url=match.source_url,
        urgent=is_urgent(match.deadline, approved_at.date()),
    )
    summary = store.find_today_summary(match.manager_id, target_day)
    if summary is not None and summary.status == "read":
        # M16: strict AC1 -- exactly one summary per manager-day, and
        # a read summary is no exception. A later item re-opens the
        # day's summary (back to unread) instead of starting a second
        # one; the re-send below delivers the updated version under
        # the same notification id, so the manager is never reminded
        # twice about the same day.
        summary.status = "unread"
    created = summary is None
    if summary is None:
        summary = IntelAlert(
            alert_id=store.next_id(),
            manager_id=match.manager_id,
            day=target_day,
            scheduled_send_at=send_at,
            recipients=resolve_recipients(match.manager_id, iam=iam),
        )
        summary.items.append(item)
        store.add(summary)
    else:
        summary.items.append(item)
        store.register_item(match.manager_id, match.item_id)
    if created:
        # Only a summary due now is sent at once; an evening approval
        # stays scheduled for the next-day 09:00 delivery.
        if (summary.scheduled_send_at is not None
                and summary.scheduled_send_at <= approved_at):
            _send_summary(store, notifier, summary, approved_at, iam=iam)
    elif summary.status == "scheduled":
        # Merged into a pending summary whose send time has arrived
        # (e.g. a next-day 09:00 summary joined by a morning approval):
        # send it now instead of leaving it unsent.
        if (summary.scheduled_send_at is not None
                and summary.scheduled_send_at <= approved_at):
            _send_summary(store, notifier, summary, approved_at, iam=iam)
    elif summary.status == "unread":
        # M1/M16: already sent but still unread, or re-opened after
        # read: re-send the updated summary so the new item actually
        # reaches the manager. _send_summary re-verifies IAM first
        # (M18), so a manager who stopped being an employee is not
        # sent to on a stale cached identity.
        _send_summary(store, notifier, summary, approved_at, iam=iam)
    return summary


def deliver_due(store: AlertStore, notifier: StaffNotificationStub,
                now: datetime, iam=None) -> list[str]:
    """Send every due summary whose send time has arrived (M10, M14, M18).

    Only summaries still marked scheduled and due are sent, plus
    unread summaries whose update re-send failed and is pending
    retry (M13); a successful send flips the status to unread (or
    clears pending_update), so calling this twice for the same due
    time sends each summary exactly once. A failed send leaves the
    summary scheduled / pending for a later retry.
    The recipient identity is re-verified through IAM immediately
    before every actual send (M18), inside _send_summary(), the
    single send gate: if IAM now reports the manager as a
    non-employee account, the summary is not sent, not marked
    delivered, and stays due for a later retry. There is no separate
    pre-check here, so every send path runs the same check.
    Returns the alert ids actually sent.
    """
    sent_ids: list[str] = []
    for summary in store.due_summaries(now):
        if _send_summary(store, notifier, summary, now, iam=iam):
            sent_ids.append(summary.alert_id)
    return sent_ids


def run_due_deliveries(store: AlertStore, notifier: StaffNotificationStub,
                       now: datetime, iam=None) -> list[str]:
    """Alias for :func:`deliver_due` (due-delivery scheduler entry)."""
    return deliver_due(store, notifier, now, iam=iam)


def mark_read(store: AlertStore, alert_id: str, auth: AuthContext) -> bool:
    """Mark an alert read after the manager views it. Only the owner may.

    The viewer identity comes from the authenticated session
    (:class:`AuthContext`, M14): an unauthenticated context raises
    PermissionError and nothing is read or changed.

    One state rule (M17): a summary whose update re-send failed and
    is still pending (pending_update) cannot be marked read. Closing
    it now would let the later retry resurrect it as unread, so the
    close is refused until the retry succeeds and clears the flag.
    Returns False in that case, and the summary stays unread.
    """
    viewer_manager_id = require_authenticated_manager(auth)
    alert = store.get(alert_id)
    if alert is None or alert.manager_id != viewer_manager_id:
        return False
    if alert.pending_update:
        return False
    if alert.status == "unread":
        alert.status = "read"
        return True
    return False
