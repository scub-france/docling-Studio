"""Team workspaces and membership API router (`/api/workspaces/*`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter

from api import deps  # noqa: TC001
from api.schemas import (
    OwnershipTransferRequest,
    WorkspaceCreateRequest,
    WorkspaceMemberResponse,
    WorkspaceMemberUpsertRequest,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
)

if TYPE_CHECKING:
    from domain.models import WorkspaceMember
    from services.workspace_service import WorkspaceView

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])


def _to_workspace_response(view: WorkspaceView) -> WorkspaceResponse:
    ws = view.workspace
    return WorkspaceResponse(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        description=ws.description,
        visibility=ws.visibility,  # type: ignore[arg-type]
        created_by_user_id=ws.created_by_user_id,
        created_at=ws.created_at.isoformat(),
        document_count=ws.document_count,
        member_role=view.member_role,  # type: ignore[arg-type]
        can_write=view.can_write,
        can_manage=view.can_manage,
    )


def _to_member_response(member: WorkspaceMember) -> WorkspaceMemberResponse:
    return WorkspaceMemberResponse(
        id=member.id,
        workspace_id=member.workspace_id,
        user_id=member.grantee_user_id,
        email=member.email,
        display_name=member.display_name,
        role=member.role,  # type: ignore[arg-type]
        added_by_user_id=member.added_by_user_id,
        created_at=member.created_at.isoformat(),
        grantee_type=member.grantee_type,  # type: ignore[arg-type]
        group_id=member.grantee_group_id,
        group_name=member.group_name,
    )


@router.get("", response_model=list[WorkspaceResponse])
async def list_workspaces(service: deps.WorkspaceServiceDep) -> list[WorkspaceResponse]:
    """List workspaces visible to the caller in the active organization."""
    views = await service.list_workspaces()
    return [_to_workspace_response(v) for v in views]


@router.post("", response_model=WorkspaceResponse, status_code=201)
async def create_workspace(
    body: WorkspaceCreateRequest,
    service: deps.WorkspaceServiceDep,
) -> WorkspaceResponse:
    """Create a new workspace inside the caller's organization."""
    view = await service.create_workspace(
        name=body.name,
        slug=body.slug,
        description=body.description,
        visibility=body.visibility,
    )
    return _to_workspace_response(view)


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: str,
    service: deps.WorkspaceServiceDep,
) -> WorkspaceResponse:
    """Get a single workspace visible to the caller."""
    return _to_workspace_response(await service.get_workspace(workspace_id))


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace(
    workspace_id: str,
    body: WorkspaceUpdateRequest,
    service: deps.WorkspaceServiceDep,
) -> WorkspaceResponse:
    """Update a workspace's name, slug, description, or visibility."""
    view = await service.update_workspace(
        workspace_id,
        name=body.name if "name" in body.model_fields_set else None,
        slug=body.slug if "slug" in body.model_fields_set else None,
        description=body.description,
        update_description="description" in body.model_fields_set,
        visibility=body.visibility if "visibility" in body.model_fields_set else None,
    )
    return _to_workspace_response(view)


@router.patch("/{workspace_id}/owner", response_model=WorkspaceResponse)
async def transfer_workspace_owner(
    workspace_id: str,
    body: OwnershipTransferRequest,
    service: deps.WorkspaceServiceDep,
) -> WorkspaceResponse:
    """Transfer workspace ownership to another member of the active organization."""
    view = await service.transfer_owner(workspace_id, body.owner_user_id)
    return _to_workspace_response(view)


@router.delete("/{workspace_id}", status_code=204, response_model=None)
async def delete_workspace(
    workspace_id: str,
    service: deps.WorkspaceServiceDep,
) -> None:
    """Delete a workspace, detaching documents and revoking pinned API keys."""
    await service.delete_workspace(workspace_id)


@router.get("/{workspace_id}/members", response_model=list[WorkspaceMemberResponse])
async def list_workspace_members(
    workspace_id: str,
    service: deps.WorkspaceServiceDep,
) -> list[WorkspaceMemberResponse]:
    """List explicit memberships for a workspace."""
    members = await service.list_members(workspace_id)
    return [_to_member_response(m) for m in members]


@router.post("/{workspace_id}/members", response_model=WorkspaceMemberResponse, status_code=201)
async def upsert_workspace_member(
    workspace_id: str,
    body: WorkspaceMemberUpsertRequest,
    service: deps.WorkspaceServiceDep,
) -> WorkspaceMemberResponse:
    """Add or update a workspace member by user ID, email, or group."""
    member = await service.upsert_member(
        workspace_id,
        user_id=body.user_id,
        email=body.email,
        group_id=body.group_id,
        role=body.role,
    )
    return _to_member_response(member)


@router.delete("/{workspace_id}/members/{member_id}", status_code=204, response_model=None)
async def delete_workspace_member(
    workspace_id: str,
    member_id: str,
    service: deps.WorkspaceServiceDep,
) -> None:
    """Remove a member from a workspace."""
    await service.remove_member(workspace_id, member_id)
