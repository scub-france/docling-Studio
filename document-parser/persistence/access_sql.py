"""Centralized SQL access predicates for tenant and document visibility scoping.

Pure persistence helper (zero imports from `api`, `services`, or `infra`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.authorization import Action, Resource

if TYPE_CHECKING:
    from domain.authorization import AccessScope


def document_read_access_sql(doc_alias: str, scope: AccessScope) -> tuple[str, tuple[object, ...]]:
    """Return a SQL predicate and bind parameters restricting `doc_alias` rows to `scope`.

    In `AUTH_MODE=disabled` or for organization/platform administrators, every
    document in `scope.org_id` is readable. For standard members (viewers,
    non-admin editors, MCP callers), only `'org'` documents and `'private'`
    documents created by `scope.user_id` are readable.
    """
    if (
        scope.auth_mode == "disabled"
        or scope.can(Action.MANAGE, Resource.ORG)
        or scope.can(Action.MANAGE, Resource.PLATFORM)
    ):
        return (f"{doc_alias}.org_id = ?", (scope.org_id,))
    return (
        f"({doc_alias}.org_id = ? AND ({doc_alias}.visibility = 'org' OR {doc_alias}.created_by_user_id = ?))",
        (scope.org_id, scope.user_id),
    )
