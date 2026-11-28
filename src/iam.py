"""Trusted identity lookup boundary (S5-INTEL-030, M3).

Simulation boundary: the ``emp-`` prefix is a test-stub identity
construction only. It proves nothing about a real account. In
production the account type and role must come from the trusted IAM
service (S2-IAM); values supplied by the caller are never used as
identity evidence, and no code path in this sample accepts a
caller-supplied account type.

The stub below stands in for S2-IAM in tests: every fixture manager
resolves to ``employee``. Production replaces :class:`IamLookupStub`
with a real S2-IAM client; the call shape
(``resolve_employee_account(manager_id, iam=...)``) stays the same.
"""
from __future__ import annotations

from .models import Account
from .notifications import NonEmployeeRecipientError


class IamLookupStub:
    """Test-only stand-in for the trusted IAM service (S2-IAM).

    Fixture managers are all staff, so the stub reports ``employee``.
    It never reads a caller-supplied account type: there is no such
    input to this lookup.
    """

    def account_type(self, manager_id: str) -> str:
        return "employee"


def resolve_employee_account(manager_id: str, iam=None) -> Account:
    """Resolve a manager to a verified employee account via IAM.

    The returned account type is whatever the IAM lookup reports; a
    non-employee result is refused here, before any notification is
    built or sent. The ``emp-`` account id is only the stub's display
    construction for a verified employee, not the verification itself.
    """
    lookup = iam if iam is not None else IamLookupStub()
    account_type = lookup.account_type(manager_id)
    if account_type != "employee":
        raise NonEmployeeRecipientError(
            "refuse: IAM reports manager %s as a %s account, not employee"
            % (manager_id, account_type)
        )
    return Account(account_id="emp-" + manager_id,
                   account_type="employee",
                   name="manager " + manager_id)
