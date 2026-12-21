"""Centralized SQL access predicates for tenant, workspace, and document visibility scoping.

Pure persistence helper (zero imports from `api`, `services`, or `infra`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.authorization import Action, Resource
from domain.models import get_utc_now
from persistence.iso_datetime import to_utc_iso

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from domain.authorization import AccessScope

# Clock used to decide whether a `document_shares` grant has expired. Module-level
# so tests can swap it (`monkeypatch.setattr(access_sql, "share_clock", ...)`);
# every predicate below also accepts an explicit `now`.
share_clock: Callable[[], datetime] = get_utc_now


def normalized_scope_email(scope: AccessScope) -> str | None:
    """Return the trimmed lowercase email from `scope`, or `None` when absent/blank."""
    if not scope.email:
        return None
    cleaned = scope.email.strip().lower()
    return cleaned or None


def active_share_sql(
    share_alias: str, now: datetime | None = None
) -> tuple[str, tuple[object, ...]]:
    """Return a SQL predicate keeping only unexpired share rows.

    Applies to both `document_shares` and `document_group_shares` (same column).

    A share with `expires_at IS NULL` never expires; otherwise it grants access
    strictly before `expires_at` (UTC) and stops at that instant.
    """
    moment = now if now is not None else share_clock()
    return (
        f"({share_alias}.expires_at IS NULL OR {share_alias}.expires_at > ?)",
        (to_utc_iso(moment),),
    )


def workspace_member_grant_sql(ws_alias: str, scope: AccessScope) -> tuple[str, tuple[object, ...]]:
    """Return a predicate true when `scope` holds a direct or group membership of `ws_alias`.

    A direct membership matches the caller's user ID or normalized email; a
    group membership matches any `workspace_group_members` row whose group
    contains the caller.
    """
    email = normalized_scope_email(scope)
    return (
        f"(EXISTS ("
        f"SELECT 1 FROM workspace_members wm "
        f"WHERE wm.workspace_id = {ws_alias}.id AND wm.org_id = {ws_alias}.org_id "
        f"AND (wm.grantee_user_id = ? OR (? IS NOT NULL AND wm.grantee_email = ?))"
        f") OR EXISTS ("
        f"SELECT 1 FROM workspace_group_members wgm "
        f"JOIN group_members wgmu ON wgmu.group_id = wgm.group_id "
        f"WHERE wgm.workspace_id = {ws_alias}.id AND wgm.org_id = {ws_alias}.org_id "
        f"AND wgmu.user_id = ?"
        f"))",
        (scope.user_id, email, email, scope.user_id),
    )


def document_read_access_sql(
    doc_alias: str, scope: AccessScope, *, now: datetime | None = None
) -> tuple[str, tuple[object, ...]]:
    """Return a SQL predicate and bind parameters restricting active `doc_alias` rows to `scope`.

    Always excludes soft-deleted documents (`deleted_at IS NULL`), and enforces
    tenant isolation (`org_id`), optional workspace pin (`workspace_id`),
    M2M API key guardrails (never `'private'` drafts or unpinned `'restricted'`
    workspaces), org/platform admin override, direct `document_shares` and
    group `document_group_shares`, and `workspaces` / `workspace_members` /
    `workspace_group_members` visibility. Expired shares (direct or group)
    grant nothing (`now` defaults to `share_clock()`).
    """
    active = f"{doc_alias}.deleted_at IS NULL"
    # M2M API keys (`dsk_...`) never read `'private'` drafts, and unpinned keys
    # never read documents inside `'restricted'` workspaces.
    if scope.api_key_id is not None:
        if scope.workspace_id is not None:
            return (
                f"({active} AND {doc_alias}.org_id = ? AND {doc_alias}.workspace_id = ? "
                f"AND {doc_alias}.visibility = 'org')",
                (scope.org_id, scope.workspace_id),
            )
        return (
            f"({active} AND {doc_alias}.org_id = ? AND {doc_alias}.visibility = 'org' AND ("
            f"{doc_alias}.workspace_id IS NULL OR EXISTS ("
            f"SELECT 1 FROM workspaces w WHERE w.id = {doc_alias}.workspace_id "
            f"AND w.org_id = {doc_alias}.org_id AND w.visibility = 'org')))",
            (scope.org_id,),
        )

    # Local `AUTH_MODE=disabled` or human org/platform admin sees all active documents in org
    # (narrowed to `scope.workspace_id` when pinned via `X-Docling-Workspace` / `DOCLING_WORKSPACE_ID`).
    if (
        scope.auth_mode == "disabled"
        or scope.can(Action.MANAGE, Resource.ORG)
        or scope.can(Action.MANAGE, Resource.PLATFORM)
    ):
        if scope.workspace_id is not None:
            return (
                f"({active} AND {doc_alias}.org_id = ? AND {doc_alias}.workspace_id = ?)",
                (scope.org_id, scope.workspace_id),
            )
        return (f"({active} AND {doc_alias}.org_id = ?)", (scope.org_id,))

    email = normalized_scope_email(scope)
    share_active, share_active_params = active_share_sql("ds", now)
    group_share_active, group_share_active_params = active_share_sql("dgs", now)
    ws_member_sql, ws_member_params = workspace_member_grant_sql("w", scope)
    visibility_clause = (
        f"({doc_alias}.created_by_user_id = ? "
        f"OR EXISTS ("
        f"SELECT 1 FROM document_shares ds "
        f"WHERE ds.document_id = {doc_alias}.id AND ds.org_id = {doc_alias}.org_id "
        f"AND (ds.grantee_user_id = ? OR (? IS NOT NULL AND ds.grantee_email = ?)) "
        f"AND {share_active}"
        f") "
        f"OR EXISTS ("
        f"SELECT 1 FROM document_group_shares dgs "
        f"JOIN group_members gm ON gm.group_id = dgs.group_id "
        f"WHERE dgs.document_id = {doc_alias}.id AND dgs.org_id = {doc_alias}.org_id "
        f"AND gm.user_id = ? AND {group_share_active}"
        f") "
        f"OR ({doc_alias}.visibility = 'org' AND ("
        f"{doc_alias}.workspace_id IS NULL OR EXISTS ("
        f"SELECT 1 FROM workspaces w "
        f"WHERE w.id = {doc_alias}.workspace_id AND w.org_id = {doc_alias}.org_id "
        f"AND (w.visibility = 'org' OR w.created_by_user_id = ? OR {ws_member_sql}"
        f")))))"
    )
    visibility_params: tuple[object, ...] = (
        scope.user_id,
        scope.user_id,
        email,
        email,
        *share_active_params,
        scope.user_id,
        *group_share_active_params,
        scope.user_id,
        *ws_member_params,
    )
    if scope.workspace_id is not None:
        return (
            f"({active} AND {doc_alias}.org_id = ? AND {doc_alias}.workspace_id = ? AND {visibility_clause})",
            (scope.org_id, scope.workspace_id, *visibility_params),
        )
    return (
        f"({active} AND {doc_alias}.org_id = ? AND {visibility_clause})",
        (scope.org_id, *visibility_params),
    )


def document_trash_access_sql(doc_alias: str, scope: AccessScope) -> tuple[str, tuple[object, ...]]:
    """Return a SQL predicate and bind parameters restricting trashed `doc_alias` rows to `scope`.

    Only soft-deleted rows (`deleted_at IS NOT NULL`) inside the caller's org are
    matched, and only when the caller is the document owner or a same-org /
    platform administrator (or running under `AUTH_MODE=disabled`). M2M API keys
    never see or manage trashed documents.
    """
    if scope.api_key_id is not None:
        return ("1 = 0", ())

    trashed = f"{doc_alias}.deleted_at IS NOT NULL"
    if (
        scope.auth_mode == "disabled"
        or scope.can(Action.MANAGE, Resource.ORG)
        or scope.can(Action.MANAGE, Resource.PLATFORM)
    ):
        if scope.workspace_id is not None:
            return (
                f"({trashed} AND {doc_alias}.org_id = ? AND {doc_alias}.workspace_id = ?)",
                (scope.org_id, scope.workspace_id),
            )
        return (f"({trashed} AND {doc_alias}.org_id = ?)", (scope.org_id,))

    if scope.workspace_id is not None:
        return (
            f"({trashed} AND {doc_alias}.org_id = ? AND {doc_alias}.workspace_id = ? "
            f"AND {doc_alias}.created_by_user_id = ?)",
            (scope.org_id, scope.workspace_id, scope.user_id),
        )
    return (
        f"({trashed} AND {doc_alias}.org_id = ? AND {doc_alias}.created_by_user_id = ?)",
        (scope.org_id, scope.user_id),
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

    member_sql, member_params = workspace_member_grant_sql(ws_alias, scope)
    visibility_clause = (
        f"({ws_alias}.visibility = 'org' OR {ws_alias}.created_by_user_id = ? OR {member_sql})"
    )
    visibility_params: tuple[object, ...] = (scope.user_id, *member_params)
    if scope.workspace_id is not None:
        return (
            f"({ws_alias}.org_id = ? AND {ws_alias}.id = ? AND {visibility_clause})",
            (scope.org_id, scope.workspace_id, *visibility_params),
        )
    return (
        f"({ws_alias}.org_id = ? AND {visibility_clause})",
        (scope.org_id, *visibility_params),
    )
