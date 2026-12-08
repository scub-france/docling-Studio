"""Multi-IdP OIDC JWT claim extraction into domain `Principal` objects.

Supports standard OIDC/OAuth2 claims (`org_id`, `organization`, `roles`, `groups`),
Zitadel project/organization URN claims (`urn:zitadel:iam:org:id`,
`urn:zitadel:iam:org:project:roles`), and explicit claim-key overrides.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, get_args

from domain.identity import (
    AuthenticationError,
    ClaimPreset,
    MissingOrganizationError,
    Principal,
)

ZITADEL_ORG_ID_CLAIM = "urn:zitadel:iam:org:id"
ZITADEL_RESOURCE_OWNER_CLAIM = "urn:zitadel:iam:user:resourceowner:id"
ZITADEL_PROJECT_ROLES_CLAIM = "urn:zitadel:iam:org:project:roles"

_VALID_PRESETS: frozenset[str] = frozenset(get_args(ClaimPreset))


def _non_empty_str(value: Any) -> str | None:
    """Return a stripped string when `value` is a non-blank `str`, else `None`."""
    if isinstance(value, str):
        stripped = value.strip()
        if stripped:
            return stripped
    return None


def _lookup_claim(claims: Mapping[str, Any], claim_key: str) -> Any:
    """Look up `claim_key` literally first, then fall back to dot-path traversal."""
    if claim_key in claims:
        return claims[claim_key]
    if "." not in claim_key:
        return None
    current: Any = claims
    for segment in claim_key.split("."):
        if not isinstance(current, Mapping) or segment not in current:
            return None
        current = current[segment]
    return current


def _coerce_roles(
    raw_roles: Any,
    *,
    org_id: str,
    allow_zitadel_map: bool,
) -> frozenset[str]:
    """Normalize role claims from lists, sets, strings, or Zitadel project-role maps."""
    if raw_roles is None:
        return frozenset()

    if isinstance(raw_roles, Mapping):
        if not allow_zitadel_map:
            return frozenset()
        extracted: set[str] = set()
        for role_name, org_mapping in raw_roles.items():
            clean_role = _non_empty_str(role_name)
            if clean_role is None:
                continue
            if isinstance(org_mapping, Mapping):
                if org_id in org_mapping:
                    extracted.add(clean_role)
            elif org_mapping is not False:
                extracted.add(clean_role)
        return frozenset(extracted)

    if isinstance(raw_roles, str):
        return frozenset(part for part in raw_roles.replace(",", " ").split() if part)

    if isinstance(raw_roles, (list, tuple, set, frozenset)):
        return frozenset(clean for item in raw_roles if (clean := _non_empty_str(item)) is not None)

    return frozenset()


@dataclass(frozen=True)
class ClaimMapper:
    """Maps verified JWT claim payloads into an immutable domain `Principal`."""

    preset: ClaimPreset = "standard"
    org_id_claim: str = ""
    roles_claim: str = ""
    user_id_claim: str = "sub"

    def __post_init__(self) -> None:
        if self.preset not in _VALID_PRESETS:
            raise ValueError(
                f"Unsupported claim preset {self.preset!r}; expected one of {sorted(_VALID_PRESETS)}"
            )

    def map_claims(self, claims: Mapping[str, Any]) -> Principal:
        """Convert verified JWT `claims` into a `Principal`.

        Raises:
            AuthenticationError: If the subject (`sub`) claim is missing or blank.
            MissingOrganizationError: If the tenant (`org_id`) claim is missing or blank.
        """
        user_key = self.user_id_claim.strip() or "sub"
        user_id = _non_empty_str(_lookup_claim(claims, user_key))
        if user_id is None:
            raise AuthenticationError(f"Token missing '{user_key}' claim")

        org_id = self._extract_org_id(claims)
        if org_id is None:
            raise MissingOrganizationError("Token missing organization context ('org_id')")

        roles = self._extract_roles(claims, org_id=org_id)
        email = _non_empty_str(claims.get("email"))
        display_name = _non_empty_str(claims.get("name")) or _non_empty_str(
            claims.get("preferred_username")
        )
        issuer = _non_empty_str(claims.get("iss"))

        return Principal(
            user_id=user_id,
            org_id=org_id,
            roles=roles,
            email=email,
            display_name=display_name,
            issuer=issuer,
        )

    def _extract_org_id(self, claims: Mapping[str, Any]) -> str | None:
        override_key = self.org_id_claim.strip()
        if override_key:
            raw_override = _lookup_claim(claims, override_key)
            if isinstance(raw_override, Mapping):
                return _non_empty_str(raw_override.get("id"))
            return _non_empty_str(raw_override)

        if self.preset == "zitadel":
            return _non_empty_str(claims.get(ZITADEL_ORG_ID_CLAIM)) or _non_empty_str(
                claims.get(ZITADEL_RESOURCE_OWNER_CLAIM)
            )

        direct = _non_empty_str(claims.get("org_id"))
        if direct is not None:
            return direct
        organization = claims.get("organization")
        if isinstance(organization, Mapping):
            return _non_empty_str(organization.get("id"))
        return _non_empty_str(organization)

    def _extract_roles(self, claims: Mapping[str, Any], *, org_id: str) -> frozenset[str]:
        override_key = self.roles_claim.strip()
        if override_key:
            raw_override = _lookup_claim(claims, override_key)
            return _coerce_roles(raw_override, org_id=org_id, allow_zitadel_map=True)

        if self.preset == "zitadel":
            return _coerce_roles(
                claims.get(ZITADEL_PROJECT_ROLES_CLAIM),
                org_id=org_id,
                allow_zitadel_map=True,
            )

        raw_roles = claims.get("roles") or claims.get("groups")
        return _coerce_roles(raw_roles, org_id=org_id, allow_zitadel_map=False)
