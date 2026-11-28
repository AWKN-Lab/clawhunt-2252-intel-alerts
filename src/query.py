"""Query interface for GET /api/intel/alerts?status= (sample).

A manager only ever sees their own records. The viewer identity
comes from the authenticated session (:class:`src.auth.AuthContext`,
M14) -- never from a caller-supplied manager id: a raw id string is
refused before any record is read.
"""
from __future__ import annotations

from .auth import AuthContext, require_authenticated_manager
from .models import IntelAlert
from .store import AlertStore


def list_alerts(store: AlertStore, auth: AuthContext,
                status: str | None = None) -> list[IntelAlert]:
    """List the viewer's own alerts, optionally filtered by status.

    ``auth`` must be an authenticated :class:`AuthContext` built from
    the platform session; an unauthenticated context (or a bare
    manager id string) raises PermissionError and returns nothing.
    """
    viewer_manager_id = require_authenticated_manager(auth)
    result = [a for a in store.alerts if a.manager_id == viewer_manager_id]
    if status is not None:
        result = [a for a in result if a.status == status]
    return result
