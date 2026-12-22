"""Centralized SQL access predicates for tenant, workspace, and document visibility scoping.

Pure persistence helper (zero imports from `api`, `services`, or `infra`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from domain.authorization import Action, Resource
from domain.models import get_utc_now
from persistence.iso_datetime import to_utc_iso

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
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


# kind -> (direct table, alias, group table, alias, resource column). Distinct aliases
# per kind keep a nested workspace subquery from shadowing the document one.
_GRANT_TABLES = {
    "document": ("document_shares", "ds", "document_group_shares", "dgs", "document_id"),
    "workspace": ("workspace_members", "wm", "workspace_group_members", "wgm", "workspace_id"),
}


def grants_sql(
    kind: Literal["document", "workspace"],
    scope: AccessScope,
    *,
    outer: str | None = None,
    ids: Sequence[str] = (),
    with_id: bool = False,
    now: datetime | None = None,
) -> tuple[str, tuple[object, ...]]:
    """Return `SELECT [resource_id,] role` over the direct `UNION ALL` group grants `scope` holds.

    Matches the `outer` row (`<outer>.id` / `<outer>.org_id`) or `ids` in `scope.org_id`.
    Document grants keep only unexpired rows (`active_share_sql`).
    """
    direct, d, group, g, col = _GRANT_TABLES[kind]
    m = f"{g}u"  # group_members alias
    if outer is not None:
        match, match_params = f"{{a}}.{col} = {outer}.id AND {{a}}.org_id = {outer}.org_id", ()
    else:
        match = f"{{a}}.org_id = ? AND {{a}}.{col} IN ({','.join('?' * len(ids))})"
        match_params = (scope.org_id, *ids)
    select = f"{{a}}.{col}, {{a}}.role" if with_id else "{a}.role"

    def live(alias: str) -> tuple[str, tuple[object, ...]]:
        if kind != "document":
            return "", ()
        sql, params = active_share_sql(alias, now)
        return f" AND {sql}", params

    (d_live, d_live_params), (g_live, g_live_params) = live(d), live(g)
    email = normalized_scope_email(scope)
    direct_params = (*match_params, scope.user_id, email, email, *d_live_params)
    return (
        f"SELECT {select.format(a=d)} FROM {direct} {d} WHERE {match.format(a=d)} "
        f"AND ({d}.grantee_user_id = ? OR (? IS NOT NULL AND {d}.grantee_email = ?)){d_live} "
        f"UNION ALL SELECT {select.format(a=g)} FROM {group} {g} "
        f"JOIN group_members {m} ON {m}.group_id = {g}.group_id "
        f"WHERE {match.format(a=g)} AND {m}.user_id = ?{g_live}",
        (*direct_params, *match_params, scope.user_id, *g_live_params),
    )


def workspace_member_grant_sql(ws_alias: str, scope: AccessScope) -> tuple[str, tuple[object, ...]]:
    """Return a predicate true when `scope` holds a direct or group membership of `ws_alias`.

    A direct membership matches the caller's user ID or normalized email; a
    group membership matches any `workspace_group_members` row whose group
    contains the caller.
    """
    grants, params = grants_sql("workspace", scope, outer=ws_alias)
    return f"EXISTS ({grants})", params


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

    share_sql, share_params = grants_sql("document", scope, outer=doc_alias, now=now)
    ws_member_sql, ws_member_params = workspace_member_grant_sql("w", scope)
    visibility_clause = (
        f"({doc_alias}.created_by_user_id = ? "
        f"OR EXISTS ({share_sql}) "
        f"OR ({doc_alias}.visibility = 'org' AND ("
        f"{doc_alias}.workspace_id IS NULL OR EXISTS ("
        f"SELECT 1 FROM workspaces w "
        f"WHERE w.id = {doc_alias}.workspace_id AND w.org_id = {doc_alias}.org_id "
        f"AND (w.visibility = 'org' OR w.created_by_user_id = ? OR {ws_member_sql}"
        f")))))"
    )
    visibility_params: tuple[object, ...] = (
        scope.user_id,
        *share_params,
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
