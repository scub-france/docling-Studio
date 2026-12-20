"""Centralized SQL access predicates for tenant, workspace, and document visibility scoping.

Pure persistence helper (zero imports from `api`, `services`, or `infra`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.authorization import Action, Resource

if TYPE_CHECKING:
    from domain.authorization import AccessScope


def normalized_scope_email(scope: AccessScope) -> str | None:
    """Return the trimmed lowercase email from `scope`, or `None` when absent/blank."""
    if not scope.email:
        return None
    cleaned = scope.email.strip().lower()
    return cleaned or None


def document_read_access_sql(doc_alias: str, scope: AccessScope) -> tuple[str, tuple[object, ...]]:
    """Return a SQL predicate and bind parameters restricting `doc_alias` rows to `scope`.

    Enforces tenant isolation (`org_id`), optional workspace pin (`workspace_id`),
    M2M API key guardrails (never `'private'` drafts or unpinned `'restricted'`
    workspaces), org/platform admin override, direct `document_shares`, and
    `workspaces` / `workspace_members` visibility.
    """
    # M2M API keys (`dsk_...`) never read `'private'` drafts, and unpinned keys
    # never read documents inside `'restricted'` workspaces.
    if scope.api_key_id is not None:
        if scope.workspace_id is not None:
            return (
                f"({doc_alias}.org_id = ? AND {doc_alias}.workspace_id = ? "
                f"AND {doc_alias}.visibility = 'org')",
                (scope.org_id, scope.workspace_id),
            )
        return (
            f"({doc_alias}.org_id = ? AND {doc_alias}.visibility = 'org' AND ("
            f"{doc_alias}.workspace_id IS NULL OR EXISTS ("
            f"SELECT 1 FROM workspaces w WHERE w.id = {doc_alias}.workspace_id "
            f"AND w.org_id = {doc_alias}.org_id AND w.visibility = 'org')))",
            (scope.org_id,),
        )

    # Local `AUTH_MODE=disabled` or human org/platform admin sees all documents in org
    # (narrowed to `scope.workspace_id` when pinned via `X-Docling-Workspace` / `DOCLING_WORKSPACE_ID`).
    if (
        scope.auth_mode == "disabled"
        or scope.can(Action.MANAGE, Resource.ORG)
        or scope.can(Action.MANAGE, Resource.PLATFORM)
    ):
        if scope.workspace_id is not None:
            return (
                f"({doc_alias}.org_id = ? AND {doc_alias}.workspace_id = ?)",
                (scope.org_id, scope.workspace_id),
            )
        return (f"{doc_alias}.org_id = ?", (scope.org_id,))

    email = normalized_scope_email(scope)
    visibility_clause = (
        f"({doc_alias}.created_by_user_id = ? "
        f"OR EXISTS ("
        f"SELECT 1 FROM document_shares ds "
        f"WHERE ds.document_id = {doc_alias}.id AND ds.org_id = {doc_alias}.org_id "
        f"AND (ds.grantee_user_id = ? OR (? IS NOT NULL AND ds.grantee_email = ?))"
        f") "
        f"OR ({doc_alias}.visibility = 'org' AND ("
        f"{doc_alias}.workspace_id IS NULL OR EXISTS ("
        f"SELECT 1 FROM workspaces w "
        f"WHERE w.id = {doc_alias}.workspace_id AND w.org_id = {doc_alias}.org_id "
        f"AND (w.visibility = 'org' OR w.created_by_user_id = ? OR EXISTS ("
        f"SELECT 1 FROM workspace_members wm "
        f"WHERE wm.workspace_id = w.id AND wm.org_id = w.org_id "
        f"AND (wm.grantee_user_id = ? OR (? IS NOT NULL AND wm.grantee_email = ?))"
        f"))))))"
    )
    visibility_params: tuple[object, ...] = (
        scope.user_id,
        scope.user_id,
        email,
        email,
        scope.user_id,
        scope.user_id,
        email,
        email,
    )
    if scope.workspace_id is not None:
        return (
            f"({doc_alias}.org_id = ? AND {doc_alias}.workspace_id = ? AND {visibility_clause})",
            (scope.org_id, scope.workspace_id, *visibility_params),
        )
    return (
        f"({doc_alias}.org_id = ? AND {visibility_clause})",
        (scope.org_id, *visibility_params),
    )


def workspace_read_access_sql(ws_alias: str, scope: AccessScope) -> tuple[str, tuple[object, ...]]:
    """Return a SQL predicate and bind parameters restricting `ws_alias` rows to `scope`."""
    if scope.api_key_id is not None:
        if scope.workspace_id is not None:
            return (
                f"({ws_alias}.org_id = ? AND {ws_alias}.id = ?)",
                (scope.org_id, scope.workspace_id),
            )
        return (
            f"({ws_alias}.org_id = ? AND {ws_alias}.visibility = 'org')",
            (scope.org_id,),
        )

    if (
        scope.auth_mode == "disabled"
        or scope.can(Action.MANAGE, Resource.ORG)
        or scope.can(Action.MANAGE, Resource.PLATFORM)
    ):
        if scope.workspace_id is not None:
            return (
                f"({ws_alias}.org_id = ? AND {ws_alias}.id = ?)",
                (scope.org_id, scope.workspace_id),
            )
        return (f"{ws_alias}.org_id = ?", (scope.org_id,))

    email = normalized_scope_email(scope)
    visibility_clause = (
        f"({ws_alias}.visibility = 'org' "
        f"OR {ws_alias}.created_by_user_id = ? "
        f"OR EXISTS ("
        f"SELECT 1 FROM workspace_members wm "
        f"WHERE wm.workspace_id = {ws_alias}.id AND wm.org_id = {ws_alias}.org_id "
        f"AND (wm.grantee_user_id = ? OR (? IS NOT NULL AND wm.grantee_email = ?))"
        f"))"
    )
    visibility_params: tuple[object, ...] = (scope.user_id, scope.user_id, email, email)
    if scope.workspace_id is not None:
        return (
            f"({ws_alias}.org_id = ? AND {ws_alias}.id = ? AND {visibility_clause})",
            (scope.org_id, scope.workspace_id, *visibility_params),
        )
    return (
        f"({ws_alias}.org_id = ? AND {visibility_clause})",
        (scope.org_id, *visibility_params),
    )
