"""Organization member directory and groups API router (`/api/org/*`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Query

from api import deps  # noqa: TC001
from api.schemas import (
    GroupCreateRequest,
    GroupMemberAddRequest,
    GroupMemberResponse,
    GroupResponse,
    GroupUpdateRequest,
    OrgMemberResponse,
)

if TYPE_CHECKING:
    from domain.models import Group, GroupMember

router = APIRouter(prefix="/api/org", tags=["org"])


def _to_group_response(group: Group) -> GroupResponse:
    return GroupResponse(
        id=group.id,
        name=group.name,
        member_count=group.member_count,
        created_at=group.created_at.isoformat(),
    )


def _to_group_member_response(member: GroupMember) -> GroupMemberResponse:
    return GroupMemberResponse(
        group_id=member.group_id,
        user_id=member.user_id,
        email=member.email,
        display_name=member.display_name,
        created_at=member.created_at.isoformat(),
    )


@router.get("/members", response_model=list[OrgMemberResponse])
async def list_org_members(
    repo: deps.OrgMemberRepositoryDep,
    q: str | None = Query(default=None, description="Optional case-insensitive filter"),
) -> list[OrgMemberResponse]:
    """List teammates seen in the caller's organization."""
    members = await repo.search(q)
    return [
        OrgMemberResponse(
            user_id=m.user_id,
            email=m.email,
            display_name=m.display_name,
            roles=list(m.roles),
            last_seen_at=m.last_seen_at.isoformat(),
        )
        for m in members
    ]


@router.get("/groups", response_model=list[GroupResponse])
async def list_groups(service: deps.GroupServiceDep) -> list[GroupResponse]:
    """List the groups of the caller's organization."""
    return [_to_group_response(g) for g in await service.list_groups()]


@router.post("/groups", response_model=GroupResponse, status_code=201)
async def create_group(body: GroupCreateRequest, service: deps.GroupServiceDep) -> GroupResponse:
    """Create a group (organization administrators only)."""
    return _to_group_response(await service.create_group(body.name))


@router.get("/groups/{group_id}", response_model=GroupResponse)
async def get_group(group_id: str, service: deps.GroupServiceDep) -> GroupResponse:
    """Get a single group of the caller's organization."""
    return _to_group_response(await service.get_group(group_id))


@router.patch("/groups/{group_id}", response_model=GroupResponse)
async def rename_group(
    group_id: str, body: GroupUpdateRequest, service: deps.GroupServiceDep
) -> GroupResponse:
    """Rename a group (organization administrators only)."""
    return _to_group_response(await service.rename_group(group_id, body.name))


@router.delete("/groups/{group_id}", status_code=204, response_model=None)
async def delete_group(group_id: str, service: deps.GroupServiceDep) -> None:
    """Delete a group and every share or workspace grant it held."""
    await service.delete_group(group_id)


@router.get("/groups/{group_id}/members", response_model=list[GroupMemberResponse])
async def list_group_members(
    group_id: str, service: deps.GroupServiceDep
) -> list[GroupMemberResponse]:
    """List the members of a group."""
    return [_to_group_member_response(m) for m in await service.list_members(group_id)]


@router.post("/groups/{group_id}/members", response_model=GroupMemberResponse, status_code=201)
async def add_group_member(
    group_id: str, body: GroupMemberAddRequest, service: deps.GroupServiceDep
) -> GroupMemberResponse:
    """Add an organization member to a group (organization administrators only)."""
    return _to_group_member_response(await service.add_member(group_id, body.user_id))


@router.delete("/groups/{group_id}/members/{user_id}", status_code=204, response_model=None)
async def remove_group_member(group_id: str, user_id: str, service: deps.GroupServiceDep) -> None:
    """Remove a user from a group (organization administrators only)."""
    await service.remove_member(group_id, user_id)
