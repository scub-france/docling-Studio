"""SQLite implementation of `domain.ports.ResourceAccessResolver`."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from domain.authorization import AccessScope, Action, Permission, Resource
from domain.ports import (
    DocumentAccessFlags,
    ResolvedResourceAccess,
    ResourceTarget,
    ResourceTargetKind,
)
from persistence.access_sql import (
    active_share_sql,
    document_read_access_sql,
    document_trash_access_sql,
    normalized_scope_email,
    workspace_read_access_sql,
)
from persistence.database import get_connection

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime

    import aiosqlite

    from domain.models import Document

_SHARE_RANK = {"viewer": 1, "editor": 2}
_WS_RANK = {"viewer": 1, "editor": 2, "admin": 3}


def _pick_highest(roles: Sequence[str], ranking: dict[str, int]) -> str | None:
    return max(roles, key=lambda r: ranking.get(r, 0), default=None)


def _is_privileged_human(scope: AccessScope) -> bool:
    return scope.api_key_id is None and (
        scope.auth_mode == "disabled"
        or scope.can(Action.MANAGE, Resource.ORG)
        or scope.can(Action.MANAGE, Resource.PLATFORM)
    )


def _shortcut_scope(scope: AccessScope) -> ResolvedResourceAccess | None:
    if scope.api_key_id is not None:
        perms = scope.permissions & (scope.allowed_permissions or frozenset())
        return ResolvedResourceAccess(
            True, replace(scope, permissions=perms, can_manage_target=False)
        )
    if _is_privileged_human(scope):
        return ResolvedResourceAccess(True, replace(scope, can_manage_target=True))
    return None


def _apply_doc_permissions(
    scope: AccessScope, *, can_write: bool, can_delete: bool, can_manage_target: bool
) -> AccessScope:
    effective = set(scope.permissions)
    if can_write:
        effective.add(Permission(Resource.DOCUMENT, Action.WRITE))
    else:
        effective.discard(Permission(Resource.DOCUMENT, Action.WRITE))
        effective.discard(Permission(Resource.STORE, Action.WRITE))
    (effective.add if can_delete else effective.discard)(
        Permission(Resource.DOCUMENT, Action.DELETE)
    )
    return replace(scope, permissions=frozenset(effective), can_manage_target=can_manage_target)


def _human_doc_caps(
    scope: AccessScope,
    doc_created_by: str,
    doc_visibility: str,
    share_role: str | None,
    ws_visibility: str | None,
    ws_creator_id: str | None,
    ws_role: str | None,
) -> tuple[bool, bool, bool]:
    is_owner = bool(doc_created_by) and doc_created_by == scope.user_id
    is_ws_admin = (ws_creator_id is not None and ws_creator_id == scope.user_id) or (
        ws_role == "admin"
    )
    can_write = (
        is_owner
        or share_role == "editor"
        or (
            doc_visibility == "org"
            and (
                is_ws_admin
                or ws_role == "editor"
                or (ws_visibility in (None, "org") and scope.can(Action.WRITE, Resource.DOCUMENT))
            )
        )
    )
    return can_write, is_owner, is_ws_admin


async def _fetch_ws_role(
    db: aiosqlite.Connection, workspace_id: str, scope: AccessScope, email: str | None
) -> str | None:
    cur = await db.execute(
        "SELECT role FROM workspace_members WHERE workspace_id = ? AND org_id = ? "
        "AND (grantee_user_id = ? OR (? IS NOT NULL AND grantee_email = ?)) "
        "UNION ALL SELECT wgm.role FROM workspace_group_members wgm "
        "JOIN group_members gm ON gm.group_id = wgm.group_id "
        "WHERE wgm.workspace_id = ? AND wgm.org_id = ? AND gm.user_id = ?",
        (
            workspace_id,
            scope.org_id,
            scope.user_id,
            email,
            email,
            workspace_id,
            scope.org_id,
            scope.user_id,
        ),
    )
    return _pick_highest([r["role"] for r in await cur.fetchall()], _WS_RANK)


async def _load_doc_grants(
    db: aiosqlite.Connection,
    scope: AccessScope,
    doc_id: str,
    workspace_id: str | None,
    now: datetime | None = None,
) -> tuple[str | None, str | None, str | None, str | None]:
    email = normalized_scope_email(scope)
    share_active, share_active_params = active_share_sql("ds", now)
    group_share_active, group_share_active_params = active_share_sql("dgs", now)
    s_cur = await db.execute(
        "SELECT ds.role FROM document_shares ds WHERE ds.document_id = ? AND ds.org_id = ? "
        "AND (ds.grantee_user_id = ? OR (? IS NOT NULL AND ds.grantee_email = ?)) "
        f"AND {share_active} "
        "UNION ALL SELECT dgs.role FROM document_group_shares dgs "
        "JOIN group_members gm ON gm.group_id = dgs.group_id "
        "WHERE dgs.document_id = ? AND dgs.org_id = ? AND gm.user_id = ? "
        f"AND {group_share_active}",
        (
            doc_id,
            scope.org_id,
            scope.user_id,
            email,
            email,
            *share_active_params,
            doc_id,
            scope.org_id,
            scope.user_id,
            *group_share_active_params,
        ),
    )
    share_role = _pick_highest([r["role"] for r in await s_cur.fetchall()], _SHARE_RANK)
    if not workspace_id:
        return share_role, None, None, None
    ws_row = await (
        await db.execute(
            "SELECT visibility, created_by_user_id FROM workspaces WHERE id = ? AND org_id = ?",
            (workspace_id, scope.org_id),
        )
    ).fetchone()
    if ws_row is None:
        return share_role, None, None, None
    ws_role = await _fetch_ws_role(db, workspace_id, scope, email)
    return share_role, ws_row["visibility"], ws_row["created_by_user_id"], ws_role


class SqliteResourceAccessResolver:
    """SQLite-backed `ResourceAccessResolver` port adapter.

    `clock` decides which `document_shares` / `document_group_shares` grants have expired; it defaults to
    `persistence.access_sql.share_clock` (UTC now) and is injectable for tests.
    """

    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock

    def _now(self) -> datetime | None:
        return self._clock() if self._clock is not None else None

    async def resolve(self, scope: AccessScope, target: ResourceTarget) -> ResolvedResourceAccess:
        if target.kind is ResourceTargetKind.WORKSPACE:
            return await self._resolve_workspace(scope, target.resource_id)
        return await self._resolve_doc_or_analysis(scope, target)

    async def _resolve_doc_or_analysis(
        self, scope: AccessScope, target: ResourceTarget
    ) -> ResolvedResourceAccess:
        now = self._now()
        doc_sql, doc_params = document_read_access_sql("d", scope, now=now)
        is_analysis = target.kind is ResourceTargetKind.ANALYSIS
        async with get_connection() as db:
            if is_analysis:
                sql = (
                    f"SELECT aj.created_by_user_id AS analysis_created_by, "
                    f"d.id AS doc_id, d.created_by_user_id AS doc_created_by, "
                    f"d.visibility AS doc_visibility, d.workspace_id, d.deleted_at "
                    f"FROM analysis_jobs aj JOIN documents d "
                    f"ON d.id = aj.document_id AND d.org_id = aj.org_id "
                    f"WHERE aj.id = ? AND aj.org_id = ? AND {doc_sql}"
                )
                params: tuple[object, ...] = (target.resource_id, scope.org_id, *doc_params)
            elif target.trash_only:
                trash_sql, trash_params = document_trash_access_sql("d", scope)
                sql = (
                    f"SELECT d.id AS doc_id, d.created_by_user_id AS doc_created_by, "
                    f"d.visibility AS doc_visibility, d.workspace_id, d.deleted_at "
                    f"FROM documents d WHERE d.id = ? AND {trash_sql}"
                )
                params = (target.resource_id, *trash_params)
            elif target.include_deleted:
                trash_sql, trash_params = document_trash_access_sql("d", scope)
                sql = (
                    f"SELECT d.id AS doc_id, d.created_by_user_id AS doc_created_by, "
                    f"d.visibility AS doc_visibility, d.workspace_id, d.deleted_at "
                    f"FROM documents d WHERE d.id = ? AND (({doc_sql}) OR ({trash_sql}))"
                )
                params = (target.resource_id, *doc_params, *trash_params)
            else:
                sql = (
                    f"SELECT d.id AS doc_id, d.created_by_user_id AS doc_created_by, "
                    f"d.visibility AS doc_visibility, d.workspace_id, d.deleted_at "
                    f"FROM documents d WHERE d.id = ? AND {doc_sql}"
                )
                params = (target.resource_id, *doc_params)
            row = await (await db.execute(sql, params)).fetchone()
            if row is None:
                return ResolvedResourceAccess(exists_or_visible=False, effective_scope=scope)
            if (short := _shortcut_scope(scope)) is not None:
                return short
            if row["deleted_at"] is not None:
                is_owner = bool(row["doc_created_by"]) and row["doc_created_by"] == scope.user_id
                can_delete = is_owner and scope.can(Action.DELETE, Resource.DOCUMENT)
                return ResolvedResourceAccess(
                    exists_or_visible=True,
                    effective_scope=_apply_doc_permissions(
                        scope,
                        can_write=is_owner,
                        can_delete=can_delete,
                        can_manage_target=can_delete,
                    ),
                )
            grants = await _load_doc_grants(db, scope, row["doc_id"], row["workspace_id"], now)
        can_write, is_owner, is_ws_admin = _human_doc_caps(
            scope, row["doc_created_by"], row["doc_visibility"], *grants
        )
        can_delete = is_owner or is_ws_admin
        if is_analysis:
            is_creator = bool(row["analysis_created_by"]) and (
                row["analysis_created_by"] == scope.user_id
            )
            can_delete = can_delete or (is_creator and can_write)
        return ResolvedResourceAccess(
            exists_or_visible=True,
            effective_scope=_apply_doc_permissions(
                scope, can_write=can_write, can_delete=can_delete, can_manage_target=can_delete
            ),
        )

    async def _resolve_workspace(
        self, scope: AccessScope, workspace_id: str
    ) -> ResolvedResourceAccess:
        ws_sql, ws_params = workspace_read_access_sql("w", scope)
        async with get_connection() as db:
            cur = await db.execute(
                f"SELECT w.id, w.visibility, w.created_by_user_id FROM workspaces w "
                f"WHERE w.id = ? AND {ws_sql}",
                (workspace_id, *ws_params),
            )
            row = await cur.fetchone()
            if row is None:
                return ResolvedResourceAccess(False, scope)
            if (short := _shortcut_scope(scope)) is not None:
                return short
            ws_role = await _fetch_ws_role(db, workspace_id, scope, normalized_scope_email(scope))
        is_ws_admin = (row["created_by_user_id"] == scope.user_id) or (ws_role == "admin")
        can_write = (
            is_ws_admin
            or ws_role == "editor"
            or (row["visibility"] == "org" and scope.can(Action.WRITE, Resource.DOCUMENT))
        )
        effective = set(scope.permissions)
        (effective.add if can_write else effective.discard)(
            Permission(Resource.DOCUMENT, Action.WRITE)
        )
        (effective.add if is_ws_admin else effective.discard)(
            Permission(Resource.DOCUMENT, Action.DELETE)
        )
        return ResolvedResourceAccess(
            True, replace(scope, permissions=frozenset(effective), can_manage_target=is_ws_admin)
        )

    async def resolve_documents_flags(
        self, scope: AccessScope, docs: Sequence[Document]
    ) -> dict[str, DocumentAccessFlags]:
        """Bulk-compute per-document capability flags in O(1) SQL queries."""
        if not docs:
            return {}
        if scope.api_key_id is not None:
            can_edit = scope.can(Action.WRITE, Resource.DOCUMENT)
            flag = DocumentAccessFlags(can_edit=can_edit, can_delete=False, can_manage_access=False)
            return {d.id: flag for d in docs}
        if _is_privileged_human(scope):
            return {d.id: DocumentAccessFlags(True, True, not d.is_sample) for d in docs}

        email = normalized_scope_email(scope)
        ws_ids = sorted({d.workspace_id for d in docs if d.workspace_id})
        share_roles, ws_info, ws_roles = await self._load_bulk_grants(
            scope, [d.id for d in docs], ws_ids, email, self._now()
        )
        flags: dict[str, DocumentAccessFlags] = {}
        for doc in docs:
            ws_vis, ws_creator = (
                ws_info.get(doc.workspace_id, (None, None)) if doc.workspace_id else (None, None)
            )
            can_write, is_owner, is_ws_admin = _human_doc_caps(
                scope,
                doc.created_by_user_id,
                doc.visibility,
                share_roles.get(doc.id),
                ws_vis,
                ws_creator,
                ws_roles.get(doc.workspace_id) if doc.workspace_id else None,
            )
            can_manage = is_owner or is_ws_admin
            flags[doc.id] = DocumentAccessFlags(
                can_write, can_manage, can_manage and not doc.is_sample
            )
        return flags

    @staticmethod
    async def _load_bulk_grants(
        scope: AccessScope,
        doc_ids: list[str],
        ws_ids: list[str],
        email: str | None,
        now: datetime | None = None,
    ) -> tuple[dict[str, str], dict[str, tuple[str, str]], dict[str, str]]:
        share_grouped: dict[str, list[str]] = {}
        ws_info: dict[str, tuple[str, str]] = {}
        ws_grouped: dict[str, list[str]] = {}
        async with get_connection() as db:
            doc_ph = ",".join("?" for _ in doc_ids)
            share_active, share_active_params = active_share_sql("ds", now)
            group_share_active, group_share_active_params = active_share_sql("dgs", now)
            s_cur = await db.execute(
                f"SELECT ds.document_id, ds.role FROM document_shares ds "
                f"WHERE ds.org_id = ? AND ds.document_id IN ({doc_ph}) "
                f"AND (ds.grantee_user_id = ? OR (? IS NOT NULL AND ds.grantee_email = ?)) "
                f"AND {share_active} "
                f"UNION ALL SELECT dgs.document_id, dgs.role FROM document_group_shares dgs "
                f"JOIN group_members gm ON gm.group_id = dgs.group_id "
                f"WHERE dgs.org_id = ? AND dgs.document_id IN ({doc_ph}) AND gm.user_id = ? "
                f"AND {group_share_active}",
                (
                    scope.org_id,
                    *doc_ids,
                    scope.user_id,
                    email,
                    email,
                    *share_active_params,
                    scope.org_id,
                    *doc_ids,
                    scope.user_id,
                    *group_share_active_params,
                ),
            )
            for r in await s_cur.fetchall():
                share_grouped.setdefault(r["document_id"], []).append(r["role"])
            if ws_ids:
                ws_ph = ",".join("?" for _ in ws_ids)
                w_cur = await db.execute(
                    f"SELECT id, visibility, created_by_user_id FROM workspaces "
                    f"WHERE org_id = ? AND id IN ({ws_ph})",
                    (scope.org_id, *ws_ids),
                )
                for r in await w_cur.fetchall():
                    ws_info[r["id"]] = (r["visibility"], r["created_by_user_id"])
                m_cur = await db.execute(
                    f"SELECT workspace_id, role FROM workspace_members "
                    f"WHERE org_id = ? AND workspace_id IN ({ws_ph}) "
                    f"AND (grantee_user_id = ? OR (? IS NOT NULL AND grantee_email = ?)) "
                    f"UNION ALL SELECT wgm.workspace_id, wgm.role "
                    f"FROM workspace_group_members wgm "
                    f"JOIN group_members gm ON gm.group_id = wgm.group_id "
                    f"WHERE wgm.org_id = ? AND wgm.workspace_id IN ({ws_ph}) "
                    f"AND gm.user_id = ?",
                    (
                        scope.org_id,
                        *ws_ids,
                        scope.user_id,
                        email,
                        email,
                        scope.org_id,
                        *ws_ids,
                        scope.user_id,
                    ),
                )
                for r in await m_cur.fetchall():
                    ws_grouped.setdefault(r["workspace_id"], []).append(r["role"])
        share_roles = {
            k: b for k, v in share_grouped.items() if (b := _pick_highest(v, _SHARE_RANK))
        }
        ws_roles = {k: b for k, v in ws_grouped.items() if (b := _pick_highest(v, _WS_RANK))}
        return share_roles, ws_info, ws_roles
