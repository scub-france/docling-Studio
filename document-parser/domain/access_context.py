"""Request- and task-scoped `AccessScope` propagation via `contextvars`.

Pure standard-library module (zero third-party imports) providing the ambient
execution context that `AccessPolicyMiddleware` binds per HTTP request and
that services, repositories, and background tasks read without threading
`scope` or `org_id` through every call signature.
"""

from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import TYPE_CHECKING

from domain.authorization import AccessScope

if TYPE_CHECKING:
    from collections.abc import Iterator

    from domain.authorization import Permission


class UnboundAccessScopeError(RuntimeError):
    """Raised when code requires an active `AccessScope` but none is bound."""


_CURRENT_ACCESS_SCOPE: ContextVar[AccessScope | None] = ContextVar(
    "docling_access_scope",
    default=None,
)

_SAFE_ORG_SEGMENT_RE = re.compile(r"\A[A-Za-z0-9._-]{1,64}\Z")


def current_access_scope() -> AccessScope | None:
    """Return the `AccessScope` bound to the current execution context, or `None`."""
    return _CURRENT_ACCESS_SCOPE.get()


def require_current_scope() -> AccessScope:
    """Return the bound `AccessScope` or fail closed with `UnboundAccessScopeError`."""
    scope = _CURRENT_ACCESS_SCOPE.get()
    if scope is None:
        raise UnboundAccessScopeError("No AccessScope is bound to the current execution context.")
    return scope


def set_access_scope(scope: AccessScope | None) -> Token[AccessScope | None]:
    """Bind `scope` (or `None` to clear) in the current context and return the reset token."""
    return _CURRENT_ACCESS_SCOPE.set(scope)


def reset_access_scope(token: Token[AccessScope | None]) -> None:
    """Restore the `AccessScope` context to the state captured by `token`."""
    _CURRENT_ACCESS_SCOPE.reset(token)


@contextmanager
def bind_access_scope(scope: AccessScope) -> Iterator[AccessScope]:
    """Bind `scope` for the duration of the block, always resetting on exit."""
    token = _CURRENT_ACCESS_SCOPE.set(scope)
    try:
        yield scope
    finally:
        _CURRENT_ACCESS_SCOPE.reset(token)


@contextmanager
def unbind_access_scope() -> Iterator[None]:
    """Mask any outer `AccessScope` with `None` for the duration of the block."""
    token = _CURRENT_ACCESS_SCOPE.set(None)
    try:
        yield
    finally:
        _CURRENT_ACCESS_SCOPE.reset(token)


@contextmanager
def system_access_scope(
    *,
    org_id: str = "default",
    user_id: str = "system",
    permissions: frozenset[Permission] | None = None,
    workspace_id: str | None = None,
) -> Iterator[AccessScope]:
    """Bind `AccessScope.system_default(...)` for internal tasks, CLI, or tests."""
    scope = AccessScope.system_default(
        org_id=org_id,
        user_id=user_id,
        permissions=permissions,
        workspace_id=workspace_id,
    )
    with bind_access_scope(scope) as bound:
        yield bound


def safe_org_segment(org_id: str) -> str:
    """Return a filesystem/path-safe directory segment for `org_id`.

    Preserves safe ASCII identifiers (`[A-Za-z0-9._-]{1,64}`, excluding `.` and `..`)
    verbatim and hashes all other values (traversal segments, slashes, unicode,
    whitespace, empty or overlong IDs) into a deterministic `org_<sha256[:32]>` token.
    """
    if org_id not in (".", "..") and _SAFE_ORG_SEGMENT_RE.fullmatch(org_id) is not None:
        return org_id
    digest = hashlib.sha256(org_id.encode("utf-8")).hexdigest()[:32]
    return f"org_{digest}"
