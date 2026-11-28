"""Query interface for GET /api/intel/alerts?status= (sample).

A manager only ever sees their own records: the viewer id is a filter,
never an optional hint.
"""
from __future__ import annotations

from .models import IntelAlert
from .store import AlertStore


def list_alerts(store: AlertStore, viewer_manager_id: str,
                status: str | None = None) -> list[IntelAlert]:
    result = [a for a in store.alerts if a.manager_id == viewer_manager_id]
    if status is not None:
        result = [a for a in result if a.status == status]
    return result
