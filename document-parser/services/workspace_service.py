"""Application service for team workspaces and workspace memberships."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.authorization import AccessScope, Action, AuthorizationError, Resource
from domain.models import Workspace, WorkspaceMember
from domain.value_objects import WorkspaceRole, WorkspaceVisibility
from services.errors import ServiceError

if TYPE_CHECKING:
    from domain.ports import GroupRepository, OrgMemberRepository, WorkspaceRepository

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_VALID_VISIBILITIES = frozenset({v.value for v in WorkspaceVisibility})
_VALID_ROLES = frozenset({r.value for r in WorkspaceRole})
_MAX_NAME_LEN = 120
_MAX_SLUG_LEN = 64


class WorkspaceValidationError(ServiceError):
    """Invalid workspace name, slug, visibility, or membership input."""

    http_status = 400


class WorkspaceConflictError(ServiceError):
    """Workspace slug already exists in the caller's organization."""

    http_status = 409


class WorkspaceNotFoundError(ServiceError):
    """Workspace or membership does not exist or is not visible."""

    http_status = 404


@dataclass(frozen=True)
class WorkspaceView:
    """Workspace paired with the active caller's role and effective capabilities."""

    workspace: Workspace
    member_role: str | None
    can_write: bool
    can_manage: bool


def _slugify(raw: str) -> str:
    slug = _SLUG_RE.sub("-", raw.strip().lower()).strip("-")
    return (slug or "workspace")[:_MAX_SLUG_LEN]


def _capabilities_for(
    scope: AccessScope, workspace: Workspace, member_role: str | None
) -> tuple[bool, bool]:
    if scope.api_key_id is not None:
        return scope.can(Action.WRITE, Resource.DOCUMENT), False
    if (
        scope.auth_mode == "disabled"
        or scope.can(Action.MANAGE, Resource.ORG)
        or scope.can(Action.MANAGE, Resource.PLATFORM)
    ):
        return True, True
    is_ws_admin = (workspace.created_by_user_id == scope.user_id) or (
        member_role == WorkspaceRole.ADMIN.value
    )
    can_write = (
        is_ws_admin
        or member_role == WorkspaceRole.EDITOR.value
        or (
            workspace.visibility == WorkspaceVisibility.ORG.value
            and scope.can(Action.WRITE, Resource.DOCUMENT)
        )
    )
    return can_write, is_ws_admin


class WorkspaceService:
    """Use-case service for workspaces and `workspace_members`."""

    def __init__(
        self,
        workspace_repo: WorkspaceRepository,
        *,
        org_member_repo: OrgMemberRepository | None = None,
        group_repo: GroupRepository | None = None,
    ) -> None:
        self._repo = workspace_repo
        self._org_member_repo = org_member_repo
        self._group_repo = group_repo

    def _to_view(
        self, scope: AccessScope, workspace: Workspace, member_role: str | None
    ) -> WorkspaceView:
        can_write, can_manage = _capabilities_for(scope, workspace, member_role)
        return WorkspaceView(
            workspace=workspace,
            member_role=member_role,
            can_write=can_write,
            can_manage=can_manage,
        )

    async def _require_manageable(
        self, workspace_id: str, action_label: str
    ) -> tuple[AccessScope, Workspace, str | None]:
        scope = require_current_scope()
        ws = await self._repo.find_by_id(workspace_id)
        if ws is None:
            raise WorkspaceNotFoundError("Workspace not found")
        member_role = await self._repo.find_member_role_for_current_user(workspace_id)
        _, can_manage = _capabilities_for(scope, ws, member_role)
        if not can_manage:
            raise AuthorizationError(
                f"Only a workspace administrator or organization administrator can {action_label}."
            )
        return scope, ws, member_role

    async def list_workspaces(self) -> list[WorkspaceView]:
        scope = require_current_scope()
        workspaces = await self._repo.find_all()
        roles = await self._repo.find_member_roles_for_current_user([w.id for w in workspaces])
        return [self._to_view(scope, ws, roles.get(ws.id)) for ws in workspaces]

    async def get_workspace(self, workspace_id: str) -> WorkspaceView:
        scope = require_current_scope()
        ws = await self._repo.find_by_id(workspace_id)
        if ws is None:
            raise WorkspaceNotFoundError("Workspace not found")
        member_role = await self._repo.find_member_role_for_current_user(workspace_id)
        return self._to_view(scope, ws, member_role)

    async def create_workspace(
        self,
        *,
        name: str,
        description: str | None = None,
        visibility: str = WorkspaceVisibility.ORG.value,
        slug: str | None = None,
    ) -> WorkspaceView:
        scope = require_current_scope()
        if scope.api_key_id is not None and scope.workspace_id is not None:
            raise AuthorizationError("Workspace-pinned API keys cannot create workspaces.")
        clean_name = name.strip()
        if not clean_name:
            raise WorkspaceValidationError("Workspace name must not be empty")
        if len(clean_name) > _MAX_NAME_LEN:
            raise WorkspaceValidationError(
                f"Workspace name must be at most {_MAX_NAME_LEN} characters"
            )
        if visibility not in _VALID_VISIBILITIES:
            raise WorkspaceValidationError(f"Invalid workspace visibility: {visibility!r}")

        explicit_slug = (slug or "").strip() or None
        candidate_slug = _slugify(explicit_slug or clean_name)
        if await self._repo.find_by_slug(candidate_slug) is not None:
            if explicit_slug is not None:
                raise WorkspaceConflictError(f"Workspace slug '{candidate_slug}' already exists")
            candidate_slug = f"{candidate_slug[:55]}-{uuid.uuid4().hex[:6]}"

        workspace = Workspace(
            org_id=scope.org_id,
            name=clean_name,
            slug=candidate_slug,
            description=(description or "").strip() or None,
            visibility=visibility,
            created_by_user_id=scope.user_id,
        )
        await self._repo.insert(workspace)
        return self._to_view(scope, workspace, None)

    async def update_workspace(
        self,
        workspace_id: str,
        *,
        name: str | None = None,
        slug: str | None = None,
        description: str | None = None,
        update_description: bool = False,
        visibility: str | None = None,
    ) -> WorkspaceView:
        scope, ws, member_role = await self._require_manageable(
            workspace_id, "update this workspace"
        )
        clean_name: str | None = None
        if name is not None:
            clean_name = name.strip()
            if not clean_name:
                raise WorkspaceValidationError("Workspace name must not be empty")
            if len(clean_name) > _MAX_NAME_LEN:
                raise WorkspaceValidationError(
                    f"Workspace name must be at most {_MAX_NAME_LEN} characters"
                )
        clean_slug: str | None = None
        if slug is not None:
            clean_slug = _slugify(slug)
            clash = await self._repo.find_by_slug(clean_slug)
            if clash is not None and clash.id != workspace_id:
                raise WorkspaceConflictError(f"Workspace slug '{clean_slug}' already exists")
        if visibility is not None and visibility not in _VALID_VISIBILITIES:
            raise WorkspaceValidationError(f"Invalid workspace visibility: {visibility!r}")

        updated = await self._repo.update(
            workspace_id,
            name=clean_name,
            slug=clean_slug,
            description=(description or "").strip() or None,
            update_description=update_description,
            visibility=visibility,
        )
        if updated is None:
            raise WorkspaceNotFoundError("Workspace not found")
        if (
            visibility == WorkspaceVisibility.RESTRICTED.value
            and ws.visibility != WorkspaceVisibility.RESTRICTED.value
        ):
            await self._repo.detach_sample_documents(workspace_id)
            updated = await self._repo.find_by_id(workspace_id) or updated
        return self._to_view(scope, updated, member_role)

    async def delete_workspace(self, workspace_id: str) -> None:
        await self._require_manageable(workspace_id, "delete this workspace")
        await self._repo.delete(workspace_id)

    async def transfer_owner(self, workspace_id: str, owner_user_id: str) -> WorkspaceView:
        """Transfer workspace ownership to another member of the active organization.

        Allowed strictly for the current workspace owner or a same-org administrator.
        """
        scope = require_current_scope()
        ws = await self._repo.find_by_id(workspace_id)
        if ws is None:
            raise WorkspaceNotFoundError("Workspace not found")
        if not scope.can_transfer_ownership(ws.created_by_user_id):
            raise AuthorizationError(
                "Only the workspace owner or an organization administrator can transfer "
                "workspace ownership."
            )

        clean_owner = owner_user_id.strip()
        if not clean_owner:
            raise WorkspaceValidationError("ownerUserId must not be empty")

        if self._org_member_repo is None:
            raise WorkspaceValidationError("Organization member directory is not available.")

        target_member = await self._org_member_repo.find_by_user_id(clean_owner)
        if target_member is None:
            raise WorkspaceValidationError(
                "Target owner must be an existing member of this organization."
            )

        updated = await self._repo.update_owner(workspace_id, clean_owner)
        if updated is None:
            raise WorkspaceNotFoundError("Workspace not found")
        member_role = await self._repo.find_member_role_for_current_user(workspace_id)
        return self._to_view(scope, updated, member_role)

    async def list_members(self, workspace_id: str) -> list[WorkspaceMember]:
        require_current_scope()
        if await self._repo.find_by_id(workspace_id) is None:
            raise WorkspaceNotFoundError("Workspace not found")
        return await self._repo.list_members(workspace_id)

    async def upsert_member(
        self,
        workspace_id: str,
        *,
        user_id: str | None = None,
        email: str | None = None,
        group_id: str | None = None,
        role: str,
    ) -> WorkspaceMember:
        scope, _, _ = await self._require_manageable(workspace_id, "manage workspace members")
        if role not in _VALID_ROLES:
            raise WorkspaceValidationError(f"Invalid workspace member role: {role!r}")
        clean_uid = (user_id or "").strip() or None
        clean_email = (email or "").strip().lower() or None
        clean_group = (group_id or "").strip() or None
        if clean_group is not None:
            if clean_uid is not None or clean_email is not None:
                raise WorkspaceValidationError(
                    "A member is either a user (userId/email) or a group (groupId), not both"
                )
            if (
                self._group_repo is not None
                and await self._group_repo.find_by_id(clean_group) is None
            ):
                raise WorkspaceNotFoundError("Group not found")
        elif clean_uid is None and clean_email is None:
            raise WorkspaceValidationError("Either userId, email, or groupId is required")
        try:
            return await self._repo.upsert_member(
                WorkspaceMember(
                    workspace_id=workspace_id,
                    org_id=scope.org_id,
                    grantee_user_id=clean_uid,
                    grantee_email=clean_email,
                    grantee_group_id=clean_group,
                    role=role,
                    added_by_user_id=scope.user_id,
                )
            )
        except LookupError as exc:
            raise WorkspaceNotFoundError("Group not found") from exc

    async def remove_member(self, workspace_id: str, member_id: str) -> None:
        await self._require_manageable(workspace_id, "manage workspace members")
        if not await self._repo.delete_member(workspace_id, member_id):
            raise WorkspaceNotFoundError("Workspace member not found")
