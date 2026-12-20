"""Organization member directory API router (`/api/org/*`)."""

from __future__ import annotations

from fastapi import APIRouter, Query

from api import deps  # noqa: TC001
from api.schemas import OrgMemberResponse

router = APIRouter(prefix="/api/org", tags=["org"])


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
