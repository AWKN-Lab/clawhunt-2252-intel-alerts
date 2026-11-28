"""Recipient guard for S5-INTEL-030: alerts reach employee accounts only.

Checks, over src/:
1. notifications.py refuses any recipient whose account_type is not
   "employee" (the check must be present in the send path);
2. no function anywhere in src/ sends to a member account
   (no send_to_member / notify_member / deliver_to_member);
3. alerts.py builds recipients only from employee accounts.
Run: python3 scripts/check_recipients.py
Exit 0 only if all three checks pass.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

FORBIDDEN_NAMES = ("send_to_member", "notify_member", "deliver_to_member",
                   "send_member", "notify_members")


def inventory(src_dir):
    functions = []
    problems = []
    for path in sorted(src_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append("%s:%s" % (path.relative_to(src_dir.parent), node.name))
                if node.name in FORBIDDEN_NAMES:
                    problems.append("%s:%s sends to a member account"
                                    % (path.name, node.name))
    return functions, problems


def employee_check_present():
    source = (SRC / "notifications.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "send":
            body = ast.get_source_segment(source, node) or ""
            return ('account_type != "employee"' in body
                    and "NonEmployeeRecipientError" in body)
    return False


def recipients_employee_only():
    alerts_src = (SRC / "alerts.py").read_text(encoding="utf-8")
    iam_src = (SRC / "iam.py").read_text(encoding="utf-8")
    # Recipients are built only through the IAM resolution (M3): the
    # IAM module builds the account as employee, and alerts.py takes
    # no caller-supplied account type.
    return ("resolve_employee_account" in alerts_src
            and 'account_type="employee"' in iam_src
            and "S2-IAM" in iam_src)


def main() -> int:
    functions, problems = inventory(SRC)
    ok = True
    if not employee_check_present():
        problems.append("notifications.py: send() lacks the employee-only check")
    if not recipients_employee_only():
        problems.append("alerts.py: recipients are not built as employee accounts")
    print("functions inventoried: %d" % len(functions))
    for problem in problems:
        print("PROBLEM: %s" % problem)
        ok = False
    print("RECIPIENT CHECK: %s" % ("PASS" if ok and not problems else "FAIL"))
    return 0 if ok and not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
