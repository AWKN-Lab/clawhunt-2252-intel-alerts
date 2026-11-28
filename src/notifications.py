"""Station notification interface stub (S5-INTEL-030).

The stub only ever sends to employee accounts. There is deliberately no
send-to-member function anywhere in this package: alerts are staff-only
by construction, and :func:`send` refuses any non-employee recipient.

Production wiring: replace :class:`StaffNotificationStub` with a client
for the real platform station-notification endpoint. The call shape
(``send(alert, recipients)``) and the employee-only rule stay the same;
see README "Integration points".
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
            "alert_id": alert.alert_id,
            "manager_id": alert.manager_id,
            "recipient_ids": [r.account_id for r in recipients],
            "item_count": len(alert.items),
        }
        self.sent.append(record)
        return record
