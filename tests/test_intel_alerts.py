"""Tests for S5-INTEL-030 intel alerts.

Fictional data only. The four acceptance criteria from the platform are
covered by test_ac1_*, test_ac2_*, test_ac3_* and test_ac4_*.
Time simulation: approval times are injected datetimes, no wall clock.
"""
from __future__ import annotations

from datetime import date, datetime

import pytest

from conftest import (EVENING, MANAGER, MORNING, OTHER_MANAGER, approve,
                      make_env, make_match)
from src.alerts import deliver_due, is_urgent, mark_read, next_send_time
from src.auth import AuthContext
from src.models import Account
from src.notifications import NonEmployeeRecipientError, StaffNotificationStub
from src.query import list_alerts


def _auth(manager_id=MANAGER, authenticated=True):
    """Authenticated session stand-in for the viewer (M14)."""
    return AuthContext(manager_id=manager_id, authenticated=authenticated)


def three_items():
    return [
        make_match("item-fict-001", title="Fictional policy item A",
                   company="Fictional Enterprise Alpha",
                   deadline=date(2026, 12, 2)),
        make_match("item-fict-002", title="Fictional policy item B",
                   company="Fictional Enterprise Beta",
                   deadline=date(2026, 12, 10)),
        make_match("item-fict-003", title="Fictional policy item C",
                   company="Fictional Enterprise Gamma",
                   deadline=date(2026, 12, 20)),
    ]


# --- AC1: same manager, 3 high-relevance items in one day -> 1 summary ---

def test_ac1_three_items_one_summary_alert():
    store, notifier = make_env()
    for match in three_items():
        approve(match, MORNING, store, notifier)
    assert len(store.alerts) == 1
    alert = store.alerts[0]
    assert alert.manager_id == MANAGER
    assert len(alert.items) == 3
    assert alert.titles() == ["Fictional policy item A",
                              "Fictional policy item B",
                              "Fictional policy item C"]


def test_ac1_summary_lists_company_deadline_and_link():
    store, notifier = make_env()
    for match in three_items():
        approve(match, MORNING, store, notifier)
    item = store.alerts[0].items[0]
    assert item.company == "Fictional Enterprise Alpha"
    assert item.deadline == date(2026, 12, 2)
    assert item.source_url == "https://example.invalid/policy/a"


def test_ac1_deadline_within_three_days_is_urgent():
    assert is_urgent(date(2026, 11, 30), date(2026, 11, 28)) is True
    assert is_urgent(date(2026, 12, 1), date(2026, 11, 28)) is True
    assert is_urgent(date(2026, 12, 2), date(2026, 11, 28)) is False
    store, notifier = make_env()
    approve(make_match(deadline=date(2026, 11, 30)), MORNING, store, notifier)
    assert store.alerts[0].items[0].urgent is True


def test_ac1_different_managers_get_separate_alerts():
    store, notifier = make_env()
    approve(make_match(manager_id=MANAGER), MORNING, store, notifier)
    approve(make_match(item_id="item-fict-002", manager_id=OTHER_MANAGER),
            MORNING, store, notifier)
    assert len(store.alerts) == 2


def test_ac1_different_days_get_separate_alerts():
    store, notifier = make_env()
    approve(make_match(), MORNING, store, notifier)
    approve(make_match(item_id="item-fict-002"),
            datetime(2026, 11, 29, 10, 30), store, notifier)
    assert len(store.alerts) == 2


# --- AC2: same item triggered twice for same manager -> no duplicate ---

def test_ac2_same_item_twice_no_duplicate():
    store, notifier = make_env()
    first = approve(make_match(), MORNING, store, notifier)
    second = approve(make_match(), MORNING, store, notifier)
    assert len(store.alerts) == 1
    assert len(store.alerts[0].items) == 1
    assert second is first


def test_ac2_same_item_twice_sends_only_once():
    store, notifier = make_env()
    approve(make_match(), MORNING, store, notifier)
    approve(make_match(), MORNING, store, notifier)
    assert len(notifier.sent) == 1


def test_ac2_same_item_different_manager_is_not_a_duplicate():
    store, notifier = make_env()
    approve(make_match(manager_id=MANAGER), MORNING, store, notifier)
    approve(make_match(manager_id=OTHER_MANAGER), MORNING, store, notifier)
    assert len(store.alerts) == 2


# --- AC3: approval after 18:00 is sent at 09:00 the next day ---

def test_ac3_after_1800_scheduled_next_day_0900():
    assert next_send_time(datetime(2026, 11, 28, 18, 30)) == datetime(2026, 11, 29, 9, 0)
    assert next_send_time(datetime(2026, 11, 28, 18, 0)) == datetime(2026, 11, 29, 9, 0)
    assert next_send_time(datetime(2026, 11, 28, 23, 59)) == datetime(2026, 11, 29, 9, 0)


def test_ac3_before_1800_sent_at_once():
    assert next_send_time(datetime(2026, 11, 28, 10, 30)) == datetime(2026, 11, 28, 10, 30)
    assert next_send_time(datetime(2026, 11, 28, 17, 59)) == datetime(2026, 11, 28, 17, 59)


def test_ac3_evening_approval_not_sent_same_day():
    store, notifier = make_env()
    alert = approve(make_match(), EVENING, store, notifier)
    assert alert is not None
    assert alert.scheduled_send_at == datetime(2026, 11, 29, 9, 0)
    assert alert.status == "scheduled"
    assert alert.sent_at is None
    assert notifier.sent == []


def test_ac3_morning_approval_sent_at_once():
    store, notifier = make_env()
    alert = approve(make_match(), MORNING, store, notifier)
    assert alert.status == "unread"
    assert alert.sent_at == MORNING
    assert len(notifier.sent) == 1


# --- AC4: recipients are employee accounts only, never member accounts ---

def test_ac4_recipients_are_employee_accounts_only():
    store, notifier = make_env()
    alert = approve(make_match(), MORNING, store, notifier)
    assert alert.recipients
    assert all(r.account_type == "employee" for r in alert.recipients)
    assert all("member" not in r.account_id for r in alert.recipients)


def test_ac4_sending_to_member_account_is_refused():
    notifier = StaffNotificationStub()
    member = Account(account_id="member-fict-001", account_type="member",
                     name="fictional member")
    store, _ = make_env()
    alert = approve(make_match(), MORNING, store, StaffNotificationStub())
    with pytest.raises(NonEmployeeRecipientError):
        notifier.send(alert, [member])
    assert notifier.sent == []


def test_ac4_no_member_account_in_sent_record():
    store, notifier = make_env()
    approve(make_match(), MORNING, store, notifier)
    assert notifier.sent[0]["recipient_ids"] == ["emp-" + MANAGER]


# --- Threshold / status guards ---

def test_score_below_85_generates_no_alert():
    store, notifier = make_env()
    assert approve(make_match(score=84), MORNING, store, notifier) is None
    assert store.alerts == []


def test_score_exactly_85_generates_alert():
    store, notifier = make_env()
    assert approve(make_match(score=85), MORNING, store, notifier) is not None
    assert len(store.alerts) == 1


def test_unapproved_status_generates_no_alert():
    store, notifier = make_env()
    assert approve(make_match(status="draft"), MORNING, store, notifier) is None
    assert approve(make_match(status="rejected"), MORNING, store, notifier) is None
    assert store.alerts == []


def test_confirmed_status_generates_alert():
    store, notifier = make_env()
    assert approve(make_match(status="confirmed"), MORNING, store, notifier) is not None


# --- Read state and query interface ---

def test_mark_read_after_viewing():
    store, notifier = make_env()
    alert = approve(make_match(), MORNING, store, notifier)
    assert mark_read(store, alert.alert_id, _auth()) is True
    assert alert.status == "read"


def test_mark_read_by_other_manager_refused():
    store, notifier = make_env()
    alert = approve(make_match(), MORNING, store, notifier)
    assert mark_read(store, alert.alert_id, _auth(OTHER_MANAGER)) is False
    assert alert.status == "unread"


def test_list_alerts_only_own_records():
    store, notifier = make_env()
    approve(make_match(manager_id=MANAGER), MORNING, store, notifier)
    approve(make_match(item_id="item-fict-002", manager_id=OTHER_MANAGER),
            MORNING, store, notifier)
    mine = list_alerts(store, _auth())
    assert len(mine) == 1
    assert mine[0].manager_id == MANAGER


def test_list_alerts_status_filter():
    store, notifier = make_env()
    alert = approve(make_match(), MORNING, store, notifier)
    assert len(list_alerts(store, _auth(), status="unread")) == 1
    assert list_alerts(store, _auth(), status="read") == []
    mark_read(store, alert.alert_id, _auth())
    assert len(list_alerts(store, _auth(), status="read")) == 1
    assert list_alerts(store, _auth(), status="unread") == []


# --- M1: summary update after send, and after read ---

def test_m1_append_to_sent_unread_summary_resends_updated_version():
    store, notifier = make_env()
    approve(make_match("item-fict-001"), MORNING, store, notifier)
    assert len(notifier.sent) == 1
    approve(make_match("item-fict-002"), datetime(2026, 11, 28, 11, 0),
            store, notifier)
    assert len(store.alerts) == 1
    assert len(store.alerts[0].items) == 2
    assert store.alerts[0].status == "unread"
    # M12: the updated summary is re-sent under the SAME notification
    # id, so the stub overwrites the one record in place instead of
    # posting a second reminder for the same summary.
    assert len(notifier.sent) == 1
    assert notifier.sent[0]["notification_id"] == store.alerts[0].alert_id
    assert notifier.sent[0]["item_count"] == 2


def test_m16_append_after_read_reopens_same_summary():
    """M16: strict AC1 -- a later item re-opens the day's summary.

    AC1 allows exactly one summary per manager-day, read or not, so
    a new item after read does not start a second summary: the same
    summary is re-opened (back to unread) and re-sent under the same
    notification id, with the new item count. No second summary and
    no second notification record are created for the same day.
    """
    store, notifier = make_env()
    first = approve(make_match("item-fict-001"), MORNING, store, notifier)
    assert mark_read(store, first.alert_id, _auth()) is True
    second = approve(make_match("item-fict-002"),
                     datetime(2026, 11, 28, 11, 0), store, notifier)
    assert len(store.alerts) == 1
    assert second is first
    assert first.status == "unread"
    assert len(first.items) == 2
    assert first.items[1].item_id == "item-fict-002"
    assert len(notifier.sent) == 1
    assert notifier.sent[0]["notification_id"] == first.alert_id
    assert notifier.sent[0]["item_count"] == 2


def test_m16_three_items_one_summary_even_after_read():
    """M16/AC1: 3 items in one day stay one summary even after read."""
    store, notifier = make_env()
    items = three_items()
    approve(items[0], MORNING, store, notifier)
    approve(items[1], datetime(2026, 11, 28, 11, 0), store, notifier)
    assert mark_read(store, store.alerts[0].alert_id, _auth()) is True
    approve(items[2], datetime(2026, 11, 28, 12, 0), store, notifier)
    assert len(store.alerts) == 1
    assert len(store.alerts[0].items) == 3
    assert store.alerts[0].status == "unread"
    assert len(notifier.sent) == 1
    assert notifier.sent[0]["notification_id"] == store.alerts[0].alert_id
    assert notifier.sent[0]["item_count"] == 3


def test_m1_append_to_pending_summary_does_not_send_early():
    store, notifier = make_env()
    approve(make_match("item-fict-001"), EVENING, store, notifier)
    approve(make_match("item-fict-002"), datetime(2026, 11, 28, 19, 0),
            store, notifier)
    assert len(store.alerts) == 1
    assert len(store.alerts[0].items) == 2
    assert store.alerts[0].status == "scheduled"
    assert notifier.sent == []


# --- M2: daytime summary sent, evening approval goes to next day ---

def test_m2_evening_approval_after_daytime_summary_goes_to_next_day():
    store, notifier = make_env()
    approve(make_match("item-fict-001"), MORNING, store, notifier)
    assert len(notifier.sent) == 1
    second = approve(make_match("item-fict-002"), EVENING, store, notifier)
    assert len(store.alerts) == 2
    assert second.day == date(2026, 11, 29)
    assert second.scheduled_send_at == datetime(2026, 11, 29, 9, 0)
    assert second.status == "scheduled"
    assert len(second.items) == 1
    # The daytime summary was not polluted with the evening item.
    assert len(store.alerts[0].items) == 1
    assert len(notifier.sent) == 1


def test_m2_next_day_summary_sent_at_0900_by_deliver_due():
    from src.alerts import deliver_due
    store, notifier = make_env()
    approve(make_match("item-fict-001"), MORNING, store, notifier)
    approve(make_match("item-fict-002"), EVENING, store, notifier)
    assert deliver_due(store, notifier, datetime(2026, 11, 29, 9, 0)) == [
        store.alerts[1].alert_id]
    assert len(notifier.sent) == 2
    assert store.alerts[1].status == "unread"


# --- M3: forged identity refused, IAM result authoritative ---

def test_m3_forged_emp_prefix_with_member_type_refused():
    notifier = StaffNotificationStub()
    forged = Account(account_id="emp-" + MANAGER, account_type="member",
                     name="forged member")
    store, _ = make_env()
    alert = approve(make_match(), MORNING, store, StaffNotificationStub())
    with pytest.raises(NonEmployeeRecipientError):
        notifier.send(alert, [forged])
    assert notifier.sent == []


class _MemberIam:
    def account_type(self, manager_id):
        return "member"


def test_m3_iam_reports_member_refuses_approval():
    store, notifier = make_env()
    with pytest.raises(NonEmployeeRecipientError):
        approve(make_match(), MORNING, store, notifier, iam=_MemberIam())
    assert store.alerts == []
    assert notifier.sent == []


def test_m3_match_carries_no_caller_account_type():
    # The caller cannot smuggle an account type in: Match has no such
    # field, and resolve_recipients takes no account type argument.
    assert not hasattr(make_match(), "account_type")


# --- M4: registered vs delivered, failed send retries ---

class _FailingNotifier(StaffNotificationStub):
    def send(self, alert, recipients):
        raise RuntimeError("fictional send failure")


def test_m4_failed_send_leaves_item_undelivered_and_retry_succeeds():
    from src.alerts import deliver_due
    store, _ = make_env()
    failing = _FailingNotifier()
    summary = approve(make_match(), MORNING, store, failing)
    assert summary is not None
    assert summary.status == "scheduled"
    assert summary.sent_at is None
    assert store.has_registered(MANAGER, "item-fict-001") is True
    assert store.has_delivered(MANAGER, "item-fict-001") is False
    _, working = make_env()
    assert deliver_due(store, working, MORNING) == [summary.alert_id]
    assert len(working.sent) == 1
    assert summary.status == "unread"
    assert store.has_delivered(MANAGER, "item-fict-001") is True


def test_m4_registered_not_delivered_before_send():
    store, notifier = make_env()
    approve(make_match(), EVENING, store, notifier)
    assert store.has_registered(MANAGER, "item-fict-001") is True
    assert store.has_delivered(MANAGER, "item-fict-001") is False
    assert notifier.sent == []


# --- M10: due-delivery scheduler ---

def test_m10_due_summary_sent_once_on_repeat_schedule():
    from src.alerts import deliver_due, run_due_deliveries
    store, notifier = make_env()
    approve(make_match(), EVENING, store, notifier)
    assert deliver_due(store, notifier, datetime(2026, 11, 29, 8, 59)) == []
    assert len(notifier.sent) == 0
    sent = run_due_deliveries(store, notifier, datetime(2026, 11, 29, 9, 0))
    assert sent == [store.alerts[0].alert_id]
    assert len(notifier.sent) == 1
    assert store.alerts[0].status == "unread"
    # Scheduling the same due summary again must not send twice.
    assert deliver_due(store, notifier, datetime(2026, 11, 29, 9, 0)) == []
    assert len(notifier.sent) == 1


def test_m10_not_due_not_sent():
    from src.alerts import deliver_due
    store, notifier = make_env()
    approve(make_match(), EVENING, store, notifier)
    assert deliver_due(store, notifier, datetime(2026, 11, 28, 23, 0)) == []
    assert notifier.sent == []
    assert store.alerts[0].status == "scheduled"


def test_m10_morning_merge_into_due_pending_summary_sends():
    store, notifier = make_env()
    approve(make_match("item-fict-001"), EVENING, store, notifier)
    merged = approve(make_match("item-fict-002"),
                     datetime(2026, 11, 29, 10, 30), store, notifier)
    assert len(store.alerts) == 1
    assert len(merged.items) == 2
    assert merged.status == "unread"
    assert len(notifier.sent) == 1


# --- M12: one notification id per summary, update overwrites in place ---

def test_m12_resend_updates_same_notification_id():
    """M12: an updated summary re-sends under the same notification id.

    The notification record is overwritten in place: still one
    record for the summary, with the new item count. No second
    reminder for the same summary is ever posted.
    """
    store, notifier = make_env()
    summary = approve(make_match("item-fict-001"), MORNING, store, notifier)
    first_id = notifier.sent[0]["notification_id"]
    assert first_id == summary.alert_id
    approve(make_match("item-fict-002"), datetime(2026, 11, 28, 11, 0),
            store, notifier)
    assert len(notifier.sent) == 1
    assert notifier.sent[0]["notification_id"] == first_id
    assert notifier.sent[0]["notification_id"] == summary.notification_id
    assert notifier.sent[0]["item_count"] == 2


def test_m16_read_summary_keeps_same_notification_id():
    """M16: re-opening after read keeps the same notification id.

    The re-opened summary re-sends under its original notification
    id, so the notification record is overwritten in place with the
    new item count; no second notification record is ever posted for
    the same manager-day.
    """
    store, notifier = make_env()
    first = approve(make_match("item-fict-001"), MORNING, store, notifier)
    assert mark_read(store, first.alert_id, _auth()) is True
    second = approve(make_match("item-fict-002"),
                     datetime(2026, 11, 28, 11, 0), store, notifier)
    assert second is first
    assert second.notification_id == first.notification_id
    assert len(notifier.sent) == 1
    assert notifier.sent[0]["notification_id"] == first.alert_id
    assert notifier.sent[0]["item_count"] == 2


# --- M13: failed update re-send is flagged and retried ---

def test_m13_failed_update_flags_pending_and_retries_via_deliver_due():
    """M13: a failed update re-send is retried by deliver_due.

    The summary stays unread with pending_update set; due_summaries
    picks it up even though it is not scheduled, and a working
    notifier delivers the updated summary exactly once under the
    same notification id.
    """
    store, notifier = make_env()
    summary = approve(make_match("item-fict-001"), MORNING, store, notifier)
    assert summary.status == "unread"
    failing = _FailingNotifier()
    approve(make_match("item-fict-002"), datetime(2026, 11, 28, 11, 0),
            store, failing)
    assert len(summary.items) == 2
    assert summary.status == "unread"
    assert summary.pending_update is True
    assert store.has_registered(MANAGER, "item-fict-002") is True
    assert store.has_delivered(MANAGER, "item-fict-002") is False
    # The failed update must be retried by the due scan, not forgotten.
    assert summary in store.due_summaries(datetime(2026, 11, 28, 11, 30))
    sent = deliver_due(store, notifier, datetime(2026, 11, 28, 11, 30))
    assert sent == [summary.alert_id]
    assert summary.pending_update is False
    assert store.has_delivered(MANAGER, "item-fict-002") is True
    assert len(notifier.sent) == 1
    assert notifier.sent[0]["notification_id"] == summary.alert_id
    assert notifier.sent[0]["item_count"] == 2
    # A second due scan sends nothing more.
    assert deliver_due(store, notifier, datetime(2026, 11, 28, 11, 30)) == []


def test_m13_failed_update_keeps_new_item_registered_not_delivered():
    """M13: a failed update loses neither the item nor the retry."""
    store, _ = make_env()
    failing = _FailingNotifier()
    summary = approve(make_match("item-fict-001"), MORNING, store,
                      StaffNotificationStub())
    approve(make_match("item-fict-002"), datetime(2026, 11, 28, 11, 0),
            store, failing)
    assert [i.item_id for i in summary.items] == ["item-fict-001",
                                                  "item-fict-002"]
    assert summary.pending_update is True
    assert summary.sent_at == MORNING


# --- M17: a pending update cannot be closed before its retry ---

def test_m17_failed_update_cannot_be_marked_read_until_retry():
    """M17 counterexample: failed update -> read attempt -> retry.

    A summary whose update re-send failed cannot be marked read: the
    close is refused while pending_update is set, so the later retry
    cannot resurrect a read summary as unread. Only after the retry
    succeeds and clears the flag can the summary be closed, and it
    then stays closed.
    """
    store, notifier = make_env()
    summary = approve(make_match("item-fict-001"), MORNING, store, notifier)
    failing = _FailingNotifier()
    approve(make_match("item-fict-002"), datetime(2026, 11, 28, 11, 0),
            store, failing)
    assert summary.pending_update is True
    assert mark_read(store, summary.alert_id, _auth()) is False
    assert summary.status == "unread"
    assert summary.pending_update is True
    sent = deliver_due(store, notifier, datetime(2026, 11, 28, 11, 30))
    assert sent == [summary.alert_id]
    assert summary.pending_update is False
    assert store.has_delivered(MANAGER, "item-fict-002") is True
    assert len(notifier.sent) == 1
    assert notifier.sent[0]["item_count"] == 2
    assert mark_read(store, summary.alert_id, _auth()) is True
    assert summary.status == "read"
    assert deliver_due(store, notifier, datetime(2026, 11, 28, 11, 30)) == []
    assert summary.status == "read"


# --- M14: IAM re-verified before due send; identity from auth context ---

class _FlippingIam:
    """IAM stub whose reported account type can change mid-test."""

    def __init__(self):
        self.account_type_value = "employee"

    def account_type(self, manager_id):
        return self.account_type_value


def test_m14_due_send_reverifies_iam():
    """M14: deliver_due re-checks IAM before sending each summary."""
    store, notifier = make_env()
    iam = _FlippingIam()
    approve(make_match(), EVENING, store, notifier, iam=iam)
    # The manager stopped being an employee before the due time:
    # the due send must be skipped, not sent, not marked delivered.
    iam.account_type_value = "member"
    assert deliver_due(store, notifier, datetime(2026, 11, 29, 9, 0),
                       iam=iam) == []
    assert notifier.sent == []
    assert store.alerts[0].status == "scheduled"
    assert store.has_delivered(MANAGER, "item-fict-001") is False
    # IAM reports employee again: the same due summary now sends.
    iam.account_type_value = "employee"
    assert deliver_due(store, notifier, datetime(2026, 11, 29, 9, 0),
                       iam=iam) == [store.alerts[0].alert_id]
    assert len(notifier.sent) == 1
    assert store.alerts[0].status == "unread"


def test_m14_due_send_skips_when_iam_reports_member():
    """M14: a due summary is never sent to a non-employee account."""
    store, notifier = make_env()
    iam = _FlippingIam()
    iam.account_type_value = "member"
    approve(make_match(), EVENING, store, notifier, iam=_FlippingIam())
    assert deliver_due(store, notifier, datetime(2026, 11, 29, 9, 0),
                       iam=iam) == []
    assert notifier.sent == []
    assert store.alerts[0].status == "scheduled"


def test_m14_unauthenticated_list_refused():
    """M14: query without an authenticated session returns nothing."""
    store, notifier = make_env()
    approve(make_match(), MORNING, store, notifier)
    with pytest.raises(PermissionError):
        list_alerts(store, _auth(authenticated=False))
    with pytest.raises(PermissionError):
        list_alerts(store, _auth(manager_id=""))
    with pytest.raises(PermissionError):
        list_alerts(store, MANAGER)


def test_m14_unauthenticated_mark_read_refused():
    """M14: read without an authenticated session changes nothing."""
    store, notifier = make_env()
    alert = approve(make_match(), MORNING, store, notifier)
    with pytest.raises(PermissionError):
        mark_read(store, alert.alert_id, _auth(authenticated=False))
    with pytest.raises(PermissionError):
        mark_read(store, alert.alert_id, MANAGER)
    assert alert.status == "unread"


# --- M18: every actual send re-verifies IAM, including appends ---

class _CountingNotifier(StaffNotificationStub):
    """Counts real send invocations (M12 in-place updates hide repeats
    in the record list, so the record count cannot tell them apart)."""

    def __init__(self):
        super().__init__()
        self.calls = 0

    def send(self, alert, recipients):
        self.calls += 1
        return super().send(alert, recipients)


def test_m18_append_after_becoming_member_reverifies_iam():
    """M18 counterexample: employee -> member, then append an item.

    Appending to an already-sent unread summary re-sends at once, so
    that path must re-verify IAM exactly like a due send: while IAM
    reports the manager as a member, no send happens (the cached
    employee identity is never reused), the new item stays registered
    but undelivered, and the summary is flagged pending_update. Once
    IAM reports employee again, the due retry sends the updated
    summary once, with a freshly resolved recipient.
    """
    store, _ = make_env()
    counting = _CountingNotifier()
    iam = _FlippingIam()
    summary = approve(make_match("item-fict-001"), MORNING, store,
                      counting, iam=iam)
    assert counting.calls == 1
    iam.account_type_value = "member"
    approve(make_match("item-fict-002"), datetime(2026, 11, 28, 11, 0),
            store, counting, iam=iam)
    assert counting.calls == 1
    assert len(summary.items) == 2
    assert summary.pending_update is True
    assert store.has_registered(MANAGER, "item-fict-002") is True
    assert store.has_delivered(MANAGER, "item-fict-002") is False
    iam.account_type_value = "employee"
    sent = deliver_due(store, counting, datetime(2026, 11, 28, 11, 30),
                       iam=iam)
    assert sent == [summary.alert_id]
    assert counting.calls == 2
    assert summary.pending_update is False
    assert store.has_delivered(MANAGER, "item-fict-002") is True
    assert summary.recipients[0].account_type == "employee"
    assert len(counting.sent) == 1
    assert counting.sent[0]["item_count"] == 2
