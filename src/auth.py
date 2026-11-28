"""Authenticated viewer identity (S5-INTEL-030, M14).

Simulation boundary: :class:`AuthContext` is a test stand-in for the
platform session. In production the FastAPI handler builds it from
the authenticated session (session token verified through S2-IAM),
never from a request body, query parameter or any other
caller-supplied value. A raw manager id string is not an identity:
``list_alerts`` and ``mark_read`` only accept an :class:`AuthContext`,
and an unauthenticated context is refused before any record is read
or changed. The sample carries no real session tokens.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AuthContext:
    """Identity of the viewer, as established by the platform session.

    ``manager_id`` is the authenticated manager; ``authenticated``
    must be True; ``source`` names where the identity came from
    (sample value: ``"platform-session"``).
    """

    manager_id: str
    authenticated: bool
    source: str = "platform-session"


def require_authenticated_manager(auth) -> str:
    """Return the viewer manager id from a trusted auth context.

    Raises PermissionError for anything that is not an authenticated
    :class:`AuthContext` with a non-empty manager id: an
    unauthenticated context, an empty identity, or a bare string
    passed in place of a context. Callers must never pass a raw
    manager id from the request here.
    """
    if not isinstance(auth, AuthContext):
        raise PermissionError(
            "unauthenticated viewer: identity must come from the "
            "platform session (AuthContext), not a caller-supplied id"
        )
    if not auth.authenticated or not auth.manager_id:
        raise PermissionError(
            "unauthenticated viewer: the platform session reports no "
            "authenticated manager"
        )
    return auth.manager_id
