"""Station notification interface stub (S5-INTEL-030).

The stub only ever sends to employee accounts. There is deliberately no
send-to-member function anywhere in this package: alerts are staff-only
by construction, and :func:`send` refuses any non-employee recipient.

Production wiring: replace :class:`StaffNotificationStub` with a client
for the real platform station-notification endpoint. The call shape
(``send(alert, recipients)``) and the employee-only rule stay the same;
see README "Integration points".

M3 identity boundary: :func:`send` checks ``account_type`` on the
``Account`` it is handed, and that account must come from the IAM
resolution in :mod:`src.iam` (production: S2-IAM). An ``emp-`` prefix
alone proves nothing: a forged account id with a member account type
is refused here exactly like any other member account.

M12 same-notification update: :func:`send` records each delivery
under the summary's stable ``notification_id`` (its ``alert_id``).
Re-sending an updated summary overwrites the record stored under
that id in place instead of appending a second record, so the
manager is never reminded twice about the same summary. A fresh
summary has a different id and therefore a different record.
"""
from __future__ import annotations

from .models import Account, IntelAlert


class NonEmployeeRecipientError(ValueError):
    """Raised when a notification recipient is not an employee account."""


class StaffNotificationStub:
    """Records staff notifications instead of delivering them."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, alert: IntelAlert, recipients: list[Account]) -> dict:
        for recipient in recipients:
            if recipient.account_type != "employee":
                raise NonEmployeeRecipientError(
                    "refuse: recipient %s is a %s account, not employee"
                    % (recipient.account_id, recipient.account_type)
                )
        record = {
            # M12: the stable notification identity; an update of the
            # same summary overwrites the record under this id.
            "notification_id": alert.notification_id,
            "alert_id": alert.alert_id,
            "manager_id": alert.manager_id,
            "recipient_ids": [r.account_id for r in recipients],
            "item_count": len(alert.items),
        }
        for index, old in enumerate(self.sent):
            if old.get("notification_id") == record["notification_id"]:
                # Same summary updated: overwrite in place, never
                # append a second reminder for the same summary.
                self.sent[index] = record
                return record
        self.sent.append(record)
        return record
