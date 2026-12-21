"""SQLite adapter for org-level groups (`groups`) and their members (`group_members`)."""

from __future__ import annotations

from domain.access_context import require_current_scope
from domain.models import Group, GroupMember
from persistence.database import get_connection
from persistence.iso_datetime import require_iso

_GROUP_SELECT = (
    "SELECT g.id, g.org_id, g.name, g.created_at, "
    "(SELECT COUNT(*) FROM group_members gm WHERE gm.group_id = g.id) AS member_count "
    "FROM groups g"
)

_MEMBER_SELECT = (
    "SELECT gm.group_id, gm.user_id, gm.created_at, om.display_name, om.email "
    "FROM group_members gm JOIN groups g ON g.id = gm.group_id "
    "LEFT JOIN org_members om ON om.org_id = g.org_id AND om.user_id = gm.user_id"
)


def _row_to_group(row) -> Group:
    return Group(
        id=row["id"],
        org_id=row["org_id"],
        name=row["name"],
        created_at=require_iso(row["created_at"]),
        member_count=int(row["member_count"] or 0),
    )


def _row_to_member(row) -> GroupMember:
    return GroupMember(
        group_id=row["group_id"],
        user_id=row["user_id"],
        created_at=require_iso(row["created_at"]),
        display_name=row["display_name"],
        email=row["email"],
    )


class SqliteGroupRepository:
    """SQLite implementation of `GroupRepository`, always scoped to the current org."""

    async def list_groups(self) -> list[Group]:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                f"{_GROUP_SELECT} WHERE g.org_id = ? ORDER BY g.name COLLATE NOCASE, g.id",
                (org_id,),
            )
            return [_row_to_group(r) for r in await cur.fetchall()]

    async def find_by_id(self, group_id: str) -> Group | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                f"{_GROUP_SELECT} WHERE g.id = ? AND g.org_id = ?", (group_id, org_id)
            )
            row = await cur.fetchone()
            return _row_to_group(row) if row else None

    async def find_by_name(self, name: str) -> Group | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                f"{_GROUP_SELECT} WHERE g.org_id = ? AND g.name = ? COLLATE NOCASE",
                (org_id, name),
            )
            row = await cur.fetchone()
            return _row_to_group(row) if row else None

    async def insert(self, group: Group) -> Group:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            await db.execute(
                "INSERT INTO groups (id, org_id, name, created_at) VALUES (?, ?, ?, ?)",
                (group.id, org_id, group.name, group.created_at.isoformat()),
            )
            await db.commit()
        created = await self.find_by_id(group.id)
        assert created is not None
        return created

    async def rename(self, group_id: str, name: str) -> Group | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                "UPDATE groups SET name = ? WHERE id = ? AND org_id = ?",
                (name, group_id, org_id),
            )
            await db.commit()
            if cur.rowcount == 0:
                return None
        return await self.find_by_id(group_id)

    async def delete(self, group_id: str) -> bool:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            # FK cascades remove members and every share or workspace grant of the group.
            cur = await db.execute(
                "DELETE FROM groups WHERE id = ? AND org_id = ?", (group_id, org_id)
            )
            await db.commit()
            return cur.rowcount > 0

    async def list_members(self, group_id: str) -> list[GroupMember]:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                f"{_MEMBER_SELECT} WHERE gm.group_id = ? AND g.org_id = ? "
                "ORDER BY COALESCE(om.display_name, om.email, gm.user_id) COLLATE NOCASE",
                (group_id, org_id),
            )
            return [_row_to_member(r) for r in await cur.fetchall()]

    async def add_member(self, group_id: str, user_id: str) -> GroupMember:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            await db.execute(
                "INSERT OR IGNORE INTO group_members (group_id, user_id, created_at) "
                "SELECT id, ?, datetime('now') FROM groups WHERE id = ? AND org_id = ?",
                (user_id, group_id, org_id),
            )
            await db.commit()
            cur = await db.execute(
                f"{_MEMBER_SELECT} WHERE gm.group_id = ? AND g.org_id = ? AND gm.user_id = ?",
                (group_id, org_id, user_id),
            )
            row = await cur.fetchone()
            assert row is not None
            return _row_to_member(row)

    async def remove_member(self, group_id: str, user_id: str) -> bool:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                "DELETE FROM group_members WHERE group_id = ? AND user_id = ? "
                "AND EXISTS (SELECT 1 FROM groups g WHERE g.id = ? AND g.org_id = ?)",
                (group_id, user_id, group_id, org_id),
            )
            await db.commit()
            return cur.rowcount > 0
