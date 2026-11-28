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
from src.alerts import is_urgent, mark_read, next_send_time
from src.models import Account
from src.notifications import NonEmployeeRecipientError, StaffNotificationStub
from src.query import list_alerts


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
    assert mark_read(store, alert.alert_id, MANAGER) is True
    assert alert.status == "read"


def test_mark_read_by_other_manager_refused():
    store, notifier = make_env()
    alert = approve(make_match(), MORNING, store, notifier)
    assert mark_read(store, alert.alert_id, OTHER_MANAGER) is False
    assert alert.status == "unread"


def test_list_alerts_only_own_records():
    store, notifier = make_env()
    approve(make_match(manager_id=MANAGER), MORNING, store, notifier)
    approve(make_match(item_id="item-fict-002", manager_id=OTHER_MANAGER),
            MORNING, store, notifier)
    mine = list_alerts(store, MANAGER)
    assert len(mine) == 1
    assert mine[0].manager_id == MANAGER


def test_list_alerts_status_filter():
    store, notifier = make_env()
    alert = approve(make_match(), MORNING, store, notifier)
    assert len(list_alerts(store, MANAGER, status="unread")) == 1
    assert list_alerts(store, MANAGER, status="read") == []
    mark_read(store, alert.alert_id, MANAGER)
    assert len(list_alerts(store, MANAGER, status="read")) == 1
    assert list_alerts(store, MANAGER, status="unread") == []
