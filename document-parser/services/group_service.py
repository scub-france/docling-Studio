"""Application service for org-level groups (teams) and their memberships."""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.authorization import Action, AuthorizationError, Resource
from domain.models import Group, GroupMember
from services.errors import ServiceError

if TYPE_CHECKING:
    from domain.ports import GroupRepository, OrgMemberRepository

MAX_GROUP_NAME_LEN = 120


class GroupValidationError(ServiceError):
    """Invalid group name or membership input."""

    http_status = 400


class GroupConflictError(ServiceError):
    """A group with the same (case-insensitive) name already exists in the org."""

    http_status = 409


class GroupNotFoundError(ServiceError):
    """Group or group member does not exist in the caller's organization."""

    http_status = 404


def _clean_name(raw: str) -> str:
    name = " ".join((raw or "").split())
    if not name:
        raise GroupValidationError("Group name is required")
    if len(name) > MAX_GROUP_NAME_LEN:
        raise GroupValidationError(f"Group name must be at most {MAX_GROUP_NAME_LEN} characters")
    return name


def _require_org_admin() -> None:
    scope = require_current_scope()
    if scope.api_key_id is not None or not (
        scope.can(Action.MANAGE, Resource.ORG) or scope.can(Action.MANAGE, Resource.PLATFORM)
    ):
        raise AuthorizationError("Only an organization administrator can manage groups.")


class GroupService:
    """Use-case service: org admins manage groups; any org member can list them."""

    def __init__(
        self,
        group_repo: GroupRepository,
        *,
        org_member_repo: OrgMemberRepository | None = None,
    ) -> None:
        self._repo = group_repo
        self._org_member_repo = org_member_repo

    async def list_groups(self) -> list[Group]:
        require_current_scope()
        return await self._repo.list_groups()

    async def get_group(self, group_id: str) -> Group:
        require_current_scope()
        group = await self._repo.find_by_id(group_id)
        if group is None:
            raise GroupNotFoundError("Group not found")
        return group

    async def create_group(self, name: str) -> Group:
        _require_org_admin()
        clean = _clean_name(name)
        if await self._repo.find_by_name(clean) is not None:
            raise GroupConflictError(f"A group named {clean!r} already exists")
        scope = require_current_scope()
        return await self._repo.insert(Group(org_id=scope.org_id, name=clean))

    async def rename_group(self, group_id: str, name: str) -> Group:
        _require_org_admin()
        clean = _clean_name(name)
        await self.get_group(group_id)
        existing = await self._repo.find_by_name(clean)
        if existing is not None and existing.id != group_id:
            raise GroupConflictError(f"A group named {clean!r} already exists")
        renamed = await self._repo.rename(group_id, clean)
        if renamed is None:
            raise GroupNotFoundError("Group not found")
        return renamed

    async def delete_group(self, group_id: str) -> None:
        _require_org_admin()
        if not await self._repo.delete(group_id):
            raise GroupNotFoundError("Group not found")

    async def list_members(self, group_id: str) -> list[GroupMember]:
        await self.get_group(group_id)
        return await self._repo.list_members(group_id)

    async def add_member(self, group_id: str, user_id: str) -> GroupMember:
        _require_org_admin()
        clean_uid = (user_id or "").strip()
        if not clean_uid:
            raise GroupValidationError("userId is required")
        await self.get_group(group_id)
        if (
            self._org_member_repo is not None
            and await self._org_member_repo.find_by_user_id(clean_uid) is None
        ):
            raise GroupValidationError("User is not a member of this organization")
        return await self._repo.add_member(group_id, clean_uid)

    async def remove_member(self, group_id: str, user_id: str) -> None:
        _require_org_admin()
        await self.get_group(group_id)
        if not await self._repo.remove_member(group_id, user_id):
            raise GroupNotFoundError("Group member not found")
