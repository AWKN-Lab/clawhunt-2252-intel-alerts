"""Shared fixtures: fictional matches and managers, test data only."""
from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.alerts import process_approval  # noqa: E402
from src.models import Match  # noqa: E402
from src.notifications import StaffNotificationStub  # noqa: E402
from src.store import AlertStore  # noqa: E402

MANAGER = "mgr-fict-001"
OTHER_MANAGER = "mgr-fict-002"


def make_match(item_id="item-fict-001", manager_id=MANAGER, score=90,
               status="suggested", title="Fictional policy item A",
               company="Fictional Enterprise Alpha",
               deadline=date(2026, 12, 2),
               source_url="https://example.invalid/policy/a"):
    return Match(item_id=item_id, manager_id=manager_id, score=score,
                 status=status, title=title, company=company,
                 deadline=deadline, source_url=source_url)


def make_env():
    return AlertStore(), StaffNotificationStub()


def approve(match, at, store, notifier, iam=None):
    return process_approval(match, at, store, notifier, iam=iam)


MORNING = datetime(2026, 11, 28, 10, 30)
EVENING = datetime(2026, 11, 28, 18, 30)
