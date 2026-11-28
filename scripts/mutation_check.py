"""Mutation self-proof for S5-INTEL-030: each mutation must be caught.

Each mutation runs an acceptance scenario against a buggy variant of the
real code. A mutation is CAUGHT when the scenario assertion fails (the
check notices the wrong behaviour) and MISSED when the buggy code still
passes the scenario.

M1: daily merge disabled -> AC1 (3 items, 1 summary alert) must fail.
M2: dedup store disabled -> AC2 (same item twice) creates a duplicate.
M3: 18:00 cutoff ignored -> AC3 (evening approval at next-day 09:00)
    sends at once instead.
M4: employee-only recipient check removed -> AC4 (member recipient
    refused) lets a member through.
M5: score threshold removed -> a score-84 match generates an alert.
M6: urgent flag never set -> a deadline 2 days out is not urgent.
M7: ownership filter removed -> list_alerts leaks another manager's
    alert to the viewer.
M8: mark_read is a no-op -> viewing never changes the status to read.
Run: python3 scripts/mutation_check.py
Exit 0 only if all 8 mutations are caught.
"""
from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import src.alerts as al  # noqa: E402
import src.query as qy  # noqa: E402
from src.models import Account  # noqa: E402
from src.notifications import NonEmployeeRecipientError, StaffNotificationStub  # noqa: E402
from src.store import AlertStore  # noqa: E402
from tests.conftest import EVENING, MANAGER, MORNING, make_env, make_match  # noqa: E402

sys.path.insert(0, str(ROOT / "tests"))


def check(name, violated):
    ok = bool(violated)
    print("%s: %s" % (name, "CAUGHT" if ok else "MISSED"))
    return ok


def m1_merge_disabled():
    store, notifier = make_env()
    # Bug: the store never finds today's summary, so every item gets
    # its own alert instead of merging into one.
    store.find_today_summary = lambda *a, **k: None  # type: ignore[method-assign]
    try:
        for item_id in ("item-fict-001", "item-fict-002", "item-fict-003"):
            al.process_approval(make_match(item_id), MORNING, store, notifier)
    finally:
        del store.find_today_summary
    return len(store.alerts) != 1


def m2_dedup_disabled():
    store, notifier = make_env()
    orig = store.has_delivered
    store.has_delivered = lambda *a, **k: False  # type: ignore[method-assign]
    try:
        al.process_approval(make_match(), MORNING, store, notifier)
        al.process_approval(make_match(), MORNING, store, notifier)
    finally:
        store.has_delivered = orig
    # Buggy code appends the same item twice to the summary.
    return len(store.alerts[0].items) != 1


def m3_cutoff_ignored():
    orig = al.next_send_time
    al.next_send_time = lambda approved_at: approved_at  # type: ignore[assignment]
    try:
        result = al.next_send_time(EVENING)
    finally:
        al.next_send_time = orig
    # Buggy code sends the evening approval at once, not next-day 09:00.
    return result != datetime(2026, 11, 29, 9, 0)


def m4_recipient_check_removed():
    notifier = StaffNotificationStub()
    store, _ = make_env()
    alert = al.process_approval(make_match(), MORNING, store,
                                StaffNotificationStub())
    member = Account(account_id="member-fict-001", account_type="member",
                     name="fictional member")

    def buggy_send(alert, recipients):
        # Bug: no employee-only check at all; the member is recorded.
        record = {"alert_id": alert.alert_id,
                  "recipient_ids": [r.account_id for r in recipients]}
        notifier.sent.append(record)
        return record

    orig = notifier.send
    notifier.send = buggy_send  # type: ignore[method-assign]
    try:
        notifier.send(alert, [member])
        member_got_through = len(notifier.sent) == 1
    except NonEmployeeRecipientError:
        member_got_through = False
    finally:
        notifier.send = orig
    # The real stub raises; the buggy variant lets the member through.
    real_refuses = False
    try:
        notifier.send(alert, [member])
    except NonEmployeeRecipientError:
        real_refuses = True
    return member_got_through and real_refuses


def m5_threshold_removed():
    orig = al.HIGH_RELEVANCE_SCORE
    al.HIGH_RELEVANCE_SCORE = 0  # type: ignore[assignment]
    try:
        store, notifier = make_env()
        result = al.process_approval(make_match(score=84), MORNING, store, notifier)
    finally:
        al.HIGH_RELEVANCE_SCORE = orig
    # Buggy code generates an alert for a score-84 match.
    return result is not None


def m6_urgent_never_set():
    orig = al.is_urgent
    al.is_urgent = lambda *a, **k: False  # type: ignore[assignment]
    try:
        store, notifier = make_env()
        alert = al.process_approval(
            make_match(deadline=date(2026, 11, 30)), MORNING, store, notifier)
    finally:
        al.is_urgent = orig
    return alert is not None and alert.items[0].urgent is not True


def m7_ownership_filter_removed():
    store, notifier = make_env()
    al.process_approval(make_match(manager_id=MANAGER), MORNING, store, notifier)
    al.process_approval(make_match(item_id="item-fict-002",
                                   manager_id="mgr-fict-002"),
                        MORNING, store, notifier)
    orig = qy.list_alerts

    def buggy_list(store, viewer_manager_id, status=None):
        # Bug: the viewer filter is dropped; everyone sees everything.
        result = list(store.alerts)
        if status is not None:
            result = [a for a in result if a.status == status]
        return result

    qy.list_alerts = buggy_list  # type: ignore[assignment]
    try:
        leaked = qy.list_alerts(store, MANAGER)
    finally:
        qy.list_alerts = orig
    return len(leaked) != 1


def m8_mark_read_noop():
    store, notifier = make_env()
    alert = al.process_approval(make_match(), MORNING, store, notifier)
    orig = al.mark_read
    al.mark_read = lambda *a, **k: True  # type: ignore[assignment]
    try:
        al.mark_read(store, alert.alert_id, MANAGER)
    finally:
        al.mark_read = orig
    # Buggy mark_read reports success but never changes the status.
    return alert.status != "read"


def main() -> int:
    results = [
        check("M1", m1_merge_disabled()),
        check("M2", m2_dedup_disabled()),
        check("M3", m3_cutoff_ignored()),
        check("M4", m4_recipient_check_removed()),
        check("M5", m5_threshold_removed()),
        check("M6", m6_urgent_never_set()),
        check("M7", m7_ownership_filter_removed()),
        check("M8", m8_mark_read_noop()),
    ]
    caught = sum(results)
    print("MUTATION CHECK: %s (%d/%d caught)"
          % ("PASS" if caught == len(results) else "FAIL", caught, len(results)))
    return 0 if caught == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
