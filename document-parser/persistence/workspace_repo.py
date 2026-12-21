"""SQLite adapter for team workspaces and workspace memberships."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.models import Workspace, WorkspaceMember
from persistence.access_sql import (
    document_read_access_sql,
    normalized_scope_email,
    workspace_read_access_sql,
)
from persistence.database import get_connection
from persistence.iso_datetime import require_iso

if TYPE_CHECKING:
    from collections.abc import Sequence

_WS_ROLE_RANK = {"viewer": 1, "editor": 2, "admin": 3}

_MEMBER_HYDRATE_SQL = (
    "SELECT wm.*, "
    "(SELECT om.display_name FROM org_members om WHERE om.org_id = wm.org_id AND ("
    "(wm.grantee_user_id IS NOT NULL AND om.user_id = wm.grantee_user_id) OR "
    "(wm.grantee_user_id IS NULL AND wm.grantee_email IS NOT NULL "
    "AND om.email IS NOT NULL AND lower(trim(om.email)) = lower(trim(wm.grantee_email)))) "
    "ORDER BY om.last_seen_at DESC, om.user_id DESC LIMIT 1) AS member_display_name, "
    "(SELECT om.email FROM org_members om WHERE om.org_id = wm.org_id AND ("
    "(wm.grantee_user_id IS NOT NULL AND om.user_id = wm.grantee_user_id) OR "
    "(wm.grantee_user_id IS NULL AND wm.grantee_email IS NOT NULL "
    "AND om.email IS NOT NULL AND lower(trim(om.email)) = lower(trim(wm.grantee_email)))) "
    "ORDER BY om.last_seen_at DESC, om.user_id DESC LIMIT 1) AS member_email "
    "FROM workspace_members wm"
)


_GROUP_MEMBER_HYDRATE_SQL = (
    "SELECT wgm.*, g.name AS group_name FROM workspace_group_members wgm "
    "JOIN groups g ON g.id = wgm.group_id AND g.org_id = wgm.org_id"
)


def _highest_ws_role(roles: Sequence[str]) -> str | None:
    return max(roles, key=lambda r: _WS_ROLE_RANK.get(r, 0), default=None)


def _row_to_workspace(row) -> Workspace:
    keys = set(row.keys())
    doc_count = row["document_count"] if "document_count" in keys else 0
    return Workspace(
        id=row["id"],
        org_id=row["org_id"],
        name=row["name"],
        slug=row["slug"],
        description=row["description"],
        visibility=row["visibility"],
        created_by_user_id=row["created_by_user_id"],
        created_at=require_iso(row["created_at"]),
        document_count=int(doc_count or 0),
    )


def _row_to_member(row) -> WorkspaceMember:
    keys = set(row.keys())
    return WorkspaceMember(
        id=row["id"],
        workspace_id=row["workspace_id"],
        org_id=row["org_id"],
        grantee_user_id=row["grantee_user_id"],
        grantee_email=row["grantee_email"],
        role=row["role"],
        added_by_user_id=row["added_by_user_id"],
        created_at=require_iso(row["created_at"]),
        display_name=row["member_display_name"] if "member_display_name" in keys else None,
        email=row["grantee_email"] or (row["member_email"] if "member_email" in keys else None),
    )


def _row_to_group_member(row) -> WorkspaceMember:
    return WorkspaceMember(
        id=row["id"],
        workspace_id=row["workspace_id"],
        org_id=row["org_id"],
        role=row["role"],
        added_by_user_id=row["added_by_user_id"],
        created_at=require_iso(row["created_at"]),
        display_name=row["group_name"],
        grantee_group_id=row["group_id"],
        group_name=row["group_name"],
    )


class SqliteWorkspaceRepository:
    """SQLite implementation of `WorkspaceRepository`."""

    async def insert(self, workspace: Workspace) -> None:
        scope = require_current_scope()
        created_by = (
            scope.user_id
            if workspace.created_by_user_id == "system"
            else workspace.created_by_user_id
        )
        async with get_connection() as db:
            await db.execute(
                "INSERT INTO workspaces "
                "(id, org_id, name, slug, description, visibility, created_by_user_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    workspace.id,
                    scope.org_id,
                    workspace.name,
                    workspace.slug,
                    workspace.description,
                    workspace.visibility,
                    created_by,
                    workspace.created_at.isoformat(),
                ),
            )
            await db.commit()
        workspace.org_id = scope.org_id
        workspace.created_by_user_id = created_by

    async def find_all(self) -> list[Workspace]:
        return await self._select_workspaces()

    async def find_by_id(self, workspace_id: str) -> Workspace | None:
        rows = await self._select_workspaces(workspace_id=workspace_id)
        return rows[0] if rows else None

    async def _select_workspaces(self, *, workspace_id: str | None = None) -> list[Workspace]:
        scope = require_current_scope()
        ws_sql, ws_params = workspace_read_access_sql("w", scope)
        doc_sql, doc_params = document_read_access_sql("d", scope)
        where = f"w.id = ? AND {ws_sql}" if workspace_id is not None else ws_sql
        params = (
            (*doc_params, workspace_id, *ws_params)
            if workspace_id is not None
            else (*doc_params, *ws_params)
        )
        async with get_connection() as db:
            cur = await db.execute(
                f"SELECT w.*, (SELECT COUNT(*) FROM documents d "
                f"WHERE d.workspace_id = w.id AND {doc_sql}) AS document_count "
                f"FROM workspaces w WHERE {where} ORDER BY lower(w.name) ASC, w.created_at ASC",
                params,
            )
            return [_row_to_workspace(row) for row in await cur.fetchall()]

    async def find_by_slug(self, slug: str) -> Workspace | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            row = await (
                await db.execute(
                    "SELECT * FROM workspaces WHERE org_id = ? AND slug = ?", (org_id, slug)
                )
            ).fetchone()
            return _row_to_workspace(row) if row else None

    async def exists_in_current_org(self, workspace_id: str) -> bool:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                "SELECT 1 FROM workspaces WHERE id = ? AND org_id = ?", (workspace_id, org_id)
            )
            return (await cur.fetchone()) is not None

    async def update(
        self,
        workspace_id: str,
        *,
        name: str | None = None,
        slug: str | None = None,
        description: str | None = None,
        update_description: bool = False,
        visibility: str | None = None,
    ) -> Workspace | None:
        org_id = require_current_scope().org_id
        active = [
            (sql, val)
            for sql, val, inc in (
                ("name = ?", name, name is not None),
                ("slug = ?", slug, slug is not None),
                ("description = ?", description, update_description),
                ("visibility = ?", visibility, visibility is not None),
            )
            if inc
        ]
        if active:
            sets = ", ".join(sql for sql, _ in active)
            async with get_connection() as db:
                cur = await db.execute(
                    f"UPDATE workspaces SET {sets} WHERE id = ? AND org_id = ?",
                    (*[val for _, val in active], workspace_id, org_id),
                )
                await db.commit()
                if cur.rowcount == 0:
                    return None
        return await self.find_by_id(workspace_id)

    async def update_owner(self, workspace_id: str, owner_user_id: str) -> Workspace | None:
        """Transfer a workspace's owner (`created_by_user_id`) within the active tenant."""
        scope = require_current_scope()
        doc_sql, doc_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cur = await db.execute(
                "UPDATE workspaces SET created_by_user_id = ? WHERE id = ? AND org_id = ?",
                (owner_user_id, workspace_id, scope.org_id),
            )
            await db.commit()
            if cur.rowcount == 0:
                return None
            row = await (
                await db.execute(
                    f"SELECT w.*, (SELECT COUNT(*) FROM documents d "
                    f"WHERE d.workspace_id = w.id AND {doc_sql}) AS document_count "
                    f"FROM workspaces w WHERE w.id = ? AND w.org_id = ?",
                    (*doc_params, workspace_id, scope.org_id),
                )
            ).fetchone()
            return _row_to_workspace(row) if row else None

    async def detach_sample_documents(self, workspace_id: str) -> int:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                "UPDATE documents SET workspace_id = NULL "
                "WHERE org_id = ? AND workspace_id = ? AND is_sample = 1",
                (org_id, workspace_id),
            )
            await db.commit()
            return max(cur.rowcount, 0)

    async def delete(self, workspace_id: str) -> bool:
        """Delete a workspace, detaching its documents and revoking any pinned API keys."""
        org_id = require_current_scope().org_id
        now_iso = datetime.now(UTC).isoformat()
        async with get_connection() as db:
            await db.execute(
                "UPDATE documents SET workspace_id = NULL WHERE org_id = ? AND workspace_id = ?",
                (org_id, workspace_id),
            )
            await db.execute(
                "UPDATE api_keys SET revoked_at = ? "
                "WHERE org_id = ? AND workspace_id = ? AND revoked_at IS NULL",
                (now_iso, org_id, workspace_id),
            )
            cur = await db.execute(
                "DELETE FROM workspaces WHERE id = ? AND org_id = ?", (workspace_id, org_id)
            )
            await db.commit()
            return cur.rowcount > 0

    async def list_members(self, workspace_id: str) -> list[WorkspaceMember]:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            backfill = await db.execute(
                """UPDATE workspace_members
                   SET grantee_user_id = (
                       SELECT om.user_id
                       FROM org_members om
                       WHERE om.org_id = workspace_members.org_id
                         AND om.email IS NOT NULL
                         AND lower(trim(om.email)) = lower(trim(workspace_members.grantee_email))
                       ORDER BY om.last_seen_at DESC, om.user_id DESC
                       LIMIT 1
                   )
                   WHERE workspace_id = ?
                     AND org_id = ?
                     AND grantee_user_id IS NULL
                     AND grantee_email IS NOT NULL
                     AND EXISTS (
                         SELECT 1 FROM org_members om
                         WHERE om.org_id = workspace_members.org_id
                           AND om.email IS NOT NULL
                           AND lower(trim(om.email)) = lower(trim(workspace_members.grantee_email))
                     )
                     AND NOT EXISTS (
                         SELECT 1 FROM workspace_members wm2
                         WHERE wm2.workspace_id = workspace_members.workspace_id
                           AND wm2.org_id = workspace_members.org_id
                           AND wm2.grantee_user_id = (
                               SELECT om2.user_id
                               FROM org_members om2
                               WHERE om2.org_id = workspace_members.org_id
                                 AND om2.email IS NOT NULL
                                 AND lower(trim(om2.email)) = lower(trim(workspace_members.grantee_email))
                               ORDER BY om2.last_seen_at DESC, om2.user_id DESC
                               LIMIT 1
                           )
                     )""",
                (workspace_id, org_id),
            )
            if backfill.rowcount > 0:
                await db.commit()
            cur = await db.execute(
                f"{_MEMBER_HYDRATE_SQL} WHERE wm.workspace_id = ? AND wm.org_id = ? "
                "ORDER BY wm.created_at ASC, wm.id ASC",
                (workspace_id, org_id),
            )
            members = [_row_to_member(row) for row in await cur.fetchall()]
            g_cur = await db.execute(
                f"{_GROUP_MEMBER_HYDRATE_SQL} WHERE wgm.workspace_id = ? AND wgm.org_id = ?",
                (workspace_id, org_id),
            )
            members.extend(_row_to_group_member(row) for row in await g_cur.fetchall())
        return sorted(members, key=lambda m: (m.created_at, m.id))

    async def find_member_role_for_current_user(self, workspace_id: str) -> str | None:
        return (await self.find_member_roles_for_current_user([workspace_id])).get(workspace_id)

    async def find_member_roles_for_current_user(
        self, workspace_ids: Sequence[str]
    ) -> dict[str, str]:
        if not workspace_ids:
            return {}
        scope = require_current_scope()
        email = normalized_scope_email(scope)
        ph = ",".join("?" for _ in workspace_ids)
        async with get_connection() as db:
            cur = await db.execute(
                f"SELECT workspace_id, role FROM workspace_members "
                f"WHERE org_id = ? AND workspace_id IN ({ph}) "
                f"AND (grantee_user_id = ? OR (? IS NOT NULL AND grantee_email = ?)) "
                f"UNION ALL SELECT wgm.workspace_id, wgm.role FROM workspace_group_members wgm "
                f"JOIN group_members gm ON gm.group_id = wgm.group_id "
                f"WHERE wgm.org_id = ? AND wgm.workspace_id IN ({ph}) AND gm.user_id = ?",
                (
                    scope.org_id,
                    *workspace_ids,
                    scope.user_id,
                    email,
                    email,
                    scope.org_id,
                    *workspace_ids,
                    scope.user_id,
                ),
            )
            grouped: dict[str, list[str]] = {}
            for row in await cur.fetchall():
                grouped.setdefault(row["workspace_id"], []).append(row["role"])
        return {
            ws_id: best
            for ws_id, roles in grouped.items()
            if (best := _highest_ws_role(roles)) is not None
        }

    async def upsert_member(self, member: WorkspaceMember) -> WorkspaceMember:
        if member.grantee_group_id:
            return await self._upsert_group_member(member)
        scope = require_current_scope()
        uid = (member.grantee_user_id or "").strip() or None
        email = (member.grantee_email or "").strip().lower() or None
        added_by = scope.user_id if member.added_by_user_id == "system" else member.added_by_user_id
        async with get_connection() as db:
            if uid is None and email is not None:
                found_cur = await db.execute(
                    "SELECT user_id FROM org_members "
                    "WHERE org_id = ? AND email IS NOT NULL AND lower(trim(email)) = ? "
                    "ORDER BY last_seen_at DESC, user_id DESC LIMIT 1",
                    (scope.org_id, email),
                )
                found_row = await found_cur.fetchone()
                if found_row is not None:
                    uid = found_row["user_id"]
            existing_id = await self._find_member_id(
                db, member.workspace_id, scope.org_id, uid, email
            )
            if existing_id is not None:
                await db.execute(
                    "UPDATE workspace_members SET role = ?, added_by_user_id = ?, "
                    "grantee_user_id = COALESCE(grantee_user_id, ?), "
                    "grantee_email = COALESCE(grantee_email, ?) WHERE id = ? AND org_id = ?",
                    (member.role, added_by, uid, email, existing_id, scope.org_id),
                )
            else:
                await db.execute(
                    "INSERT INTO workspace_members (id, workspace_id, org_id, grantee_user_id, "
                    "grantee_email, role, added_by_user_id, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        member.id,
                        member.workspace_id,
                        scope.org_id,
                        uid,
                        email,
                        member.role,
                        added_by,
                        member.created_at.isoformat(),
                    ),
                )
            target_id = existing_id or member.id
            await db.commit()
            row = await (
                await db.execute(
                    f"{_MEMBER_HYDRATE_SQL} WHERE wm.id = ? AND wm.org_id = ?",
                    (target_id, scope.org_id),
                )
            ).fetchone()
            assert row is not None
            return _row_to_member(row)

    @staticmethod
    async def _find_member_id(
        db, workspace_id: str, org_id: str, uid: str | None, email: str | None
    ) -> str | None:
        for col, val in (("grantee_user_id", uid), ("grantee_email", email)):
            if val is not None:
                cur = await db.execute(
                    f"SELECT id FROM workspace_members WHERE workspace_id = ? AND org_id = ? AND {col} = ?",
                    (workspace_id, org_id, val),
                )
                if (row := await cur.fetchone()) is not None:
                    return row["id"]
        return None

    async def _upsert_group_member(self, member: WorkspaceMember) -> WorkspaceMember:
        scope = require_current_scope()
        added_by = scope.user_id if member.added_by_user_id == "system" else member.added_by_user_id
        async with get_connection() as db:
            await db.execute(
                "INSERT INTO workspace_group_members (id, workspace_id, org_id, group_id, role, "
                "added_by_user_id, created_at) "
                "SELECT ?, ?, ?, g.id, ?, ?, ? FROM groups g WHERE g.id = ? AND g.org_id = ? "
                "ON CONFLICT (workspace_id, group_id) DO UPDATE SET role = excluded.role, "
                "added_by_user_id = excluded.added_by_user_id",
                (
                    member.id,
                    member.workspace_id,
                    scope.org_id,
                    member.role,
                    added_by,
                    member.created_at.isoformat(),
                    member.grantee_group_id,
                    scope.org_id,
                ),
            )
            await db.commit()
            row = await (
                await db.execute(
                    f"{_GROUP_MEMBER_HYDRATE_SQL} WHERE wgm.workspace_id = ? AND wgm.org_id = ? "
                    "AND wgm.group_id = ?",
                    (member.workspace_id, scope.org_id, member.grantee_group_id),
                )
            ).fetchone()
            if row is None:
                raise LookupError("Group not found")
            return _row_to_group_member(row)

    async def delete_member(self, workspace_id: str, member_id: str) -> bool:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            deleted = 0
            for table in ("workspace_members", "workspace_group_members"):
                cur = await db.execute(
                    f"DELETE FROM {table} WHERE id = ? AND workspace_id = ? AND org_id = ?",
                    (member_id, workspace_id, org_id),
                )
                deleted += cur.rowcount
            await db.commit()
            return deleted > 0
