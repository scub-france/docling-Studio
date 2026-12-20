"""Application service for organization-scoped M2M API key lifecycle management.

Enforces naming, permission-catalog validation, privilege-escalation guards
(a caller can only mint keys within their own effective `AccessScope`),
strict tenant isolation, and secret hygiene (plaintext keys are returned once
on creation and never persisted or logged).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.authorization import (
    AuthorizationError,
    Permission,
    parse_permission_key,
)
from domain.identity import (
    API_KEY_PREFIX,
    IssuedApiKey,
    ScopedApiKey,
    generate_api_key_secret,
)
from services.errors import ServiceError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from domain.ports import ApiKeyRepository, WorkspaceRepository

logger = logging.getLogger(__name__)

MAX_API_KEY_NAME_LENGTH = 120


class ApiKeyError(ServiceError):
    """Base error for API key management rejections."""

    http_status: int = 400


class ApiKeyValidationError(ApiKeyError):
    """Raised when an API key request carries invalid name, permissions, or expiry."""

    http_status: int = 422


class ApiKeyNotFoundError(ApiKeyError):
    """Raised when an API key does not exist within the caller's organization."""

    http_status: int = 404


def _normalize_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _parse_permissions(raw_permissions: Iterable[Permission | str]) -> frozenset[Permission]:
    resolved: set[Permission] = set()
    invalid: list[str] = []
    for raw in raw_permissions:
        if isinstance(raw, Permission):
            resolved.add(raw)
            continue
        cleaned = raw.strip()
        try:
            resolved.add(parse_permission_key(cleaned))
        except ValueError:
            invalid.append(raw)
    if invalid:
        raise ApiKeyValidationError(f"Unknown permission(s): {', '.join(sorted(set(invalid)))}")
    if not resolved:
        raise ApiKeyValidationError("At least one permission must be granted to an API key")
    return frozenset(resolved)


class ApiKeyService:
    """Use-case service for creating, listing, and revoking organization-scoped API keys."""

    def __init__(
        self,
        repo: ApiKeyRepository,
        *,
        workspace_repo: WorkspaceRepository | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repo = repo
        self._workspace_repo = workspace_repo
        self._clock = clock

    def _now(self) -> datetime:
        return _normalize_utc(self._clock()) if self._clock is not None else datetime.now(UTC)

    async def create_key(
        self,
        *,
        name: str,
        permissions: Iterable[Permission | str],
        expires_at: datetime | None = None,
        workspace_id: str | None = None,
    ) -> IssuedApiKey:
        """Mint a new scoped API key bound to the active `AccessScope` and return its secret once."""
        scope = require_current_scope()
        clean_name = name.strip()
        if not clean_name:
            raise ApiKeyValidationError("API key name must not be empty")
        if len(clean_name) > MAX_API_KEY_NAME_LENGTH:
            raise ApiKeyValidationError(
                f"API key name must be at most {MAX_API_KEY_NAME_LENGTH} characters"
            )

        requested_permissions = _parse_permissions(permissions)
        disallowed = requested_permissions - scope.permissions
        if disallowed:
            missing = ", ".join(sorted(p.key for p in disallowed))
            raise AuthorizationError(
                f"Cannot grant permissions outside caller's effective scope: {missing}"
            )

        now = self._now()
        normalized_expiry: datetime | None = None
        if expires_at is not None:
            normalized_expiry = _normalize_utc(expires_at)
            if normalized_expiry <= now:
                raise ApiKeyValidationError("expires_at must be in the future")

        clean_workspace_id = (
            workspace_id.strip() if workspace_id is not None and workspace_id.strip() else None
        )
        if clean_workspace_id is not None and self._workspace_repo is not None:
            exists = await self._workspace_repo.exists_in_current_org(clean_workspace_id)
            if not exists:
                raise ApiKeyNotFoundError(f"Workspace '{clean_workspace_id}' not found")

        plaintext_key, key_prefix, key_hash = generate_api_key_secret(prefix=API_KEY_PREFIX)
        api_key = ScopedApiKey(
            id=f"key_{uuid.uuid4().hex}",
            prefix=API_KEY_PREFIX,
            key_prefix=key_prefix,
            key_hash=key_hash,
            org_id=scope.org_id,
            created_by_user_id=scope.user_id,
            allowed_permissions=requested_permissions,
            name=clean_name,
            expires_at=normalized_expiry,
            revoked_at=None,
            created_at=now,
            workspace_id=clean_workspace_id,
        )
        await self._repo.insert(api_key)
        logger.info(
            "Created scoped API key id=%s key_prefix=%s org_id=%s created_by=%s permissions=%d",
            api_key.id,
            api_key.key_prefix,
            api_key.org_id,
            api_key.created_by_user_id,
            len(api_key.allowed_permissions),
        )
        return IssuedApiKey(api_key=api_key, plaintext_key=plaintext_key)

    async def list_keys(
        self,
        *,
        include_revoked: bool = True,
    ) -> list[ScopedApiKey]:
        """List API key metadata belonging strictly to the active `AccessScope` organization."""
        require_current_scope()
        return await self._repo.list_for_current_org(include_revoked=include_revoked)

    async def revoke_key(
        self,
        key_id: str,
    ) -> ScopedApiKey:
        """Revoke an API key inside the active `AccessScope` org (404 if missing or foreign)."""
        scope = require_current_scope()
        existing = await self._repo.find_by_id(key_id)
        if existing is None:
            raise ApiKeyNotFoundError(f"API key '{key_id}' not found")
        if existing.is_revoked:
            return existing
        now = self._now()
        await self._repo.revoke(key_id, revoked_at=now)
        logger.info(
            "Revoked scoped API key id=%s key_prefix=%s org_id=%s revoked_by=%s",
            existing.id,
            existing.key_prefix,
            scope.org_id,
            scope.user_id,
        )
        return replace(existing, revoked_at=now)
