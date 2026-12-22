"""Provider-agnostic OIDC JWT claim extraction into domain `Principal` objects.

Supports standard OIDC/OAuth2 claims (`org_id`, `organization`, `roles`, `groups`)
as well as comma-separated claim-key lists and dot-path overrides for any IdP.
Role claims may be arrays, comma/space-delimited strings, or `{role: {org_id: ...}}`
grant maps.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from domain.identity import (
    AuthenticationError,
    MissingOrganizationError,
    Principal,
)

DEFAULT_ORG_ID_CLAIMS: tuple[str, ...] = ("org_id", "organization")
DEFAULT_ROLES_CLAIMS: tuple[str, ...] = ("roles", "groups")


def _non_empty_str(value: Any) -> str | None:
    """Return a stripped string when `value` is a non-blank `str`, else `None`."""
    if isinstance(value, str):
        stripped = value.strip()
        if stripped:
            return stripped
    return None


def parse_claim_keys(raw: str, defaults: tuple[str, ...]) -> tuple[str, ...]:
    """Parse a comma-separated list of claim keys, falling back to `defaults` when empty."""
    keys = tuple(item.strip() for item in raw.split(",") if item.strip())
    return keys if keys else defaults


def lookup_claim(claims: Mapping[str, Any], claim_key: str) -> Any:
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


def role_grant_orgs(claims: Mapping[str, Any], roles_claim: str) -> set[str]:
    """Organizations named in the first `{role: {org_id: ...}}` grant map found
    under the roles claim keys; empty when the token carries no such map."""
    for key in parse_claim_keys(roles_claim, DEFAULT_ROLES_CLAIMS):
        roles = lookup_claim(claims, key)
        if not isinstance(roles, Mapping):
            continue
        orgs = {
            clean
            for grant in roles.values()
            if isinstance(grant, Mapping)
            for org in grant
            if (clean := _non_empty_str(org)) is not None
        }
        if orgs:
            return orgs
    return set()


def _coerce_roles(raw_roles: Any, *, org_id: str) -> frozenset[str]:
    """Normalize role claims from lists, sets, strings, or org-scoped role maps."""
    if raw_roles is None:
        return frozenset()

    if isinstance(raw_roles, Mapping):
        extracted: set[str] = set()
        for role_name, org_mapping in raw_roles.items():
            clean_role = _non_empty_str(role_name)
            if clean_role is None:
                continue
            if isinstance(org_mapping, Mapping):
                if org_id in org_mapping:
                    extracted.add(clean_role)
            elif org_mapping is not False and org_mapping is not None:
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

    org_id_claim: str = ""
    roles_claim: str = ""
    user_id_claim: str = "sub"
    role_map: Mapping[str, str] = field(default_factory=dict)
    # Operator-configured organization (`DEFAULT_ORG_ID`) for single-organization
    # deployments whose IdP issues no org claim. Only used when the token carries
    # neither an org claim nor a role-grant map naming another organization; an
    # explicit claim always wins. `None`/empty keeps the strict default.
    default_org_id: str | None = None
    # Roles granted to tokens placed in `default_org_id` by the fallback above,
    # never to a token carrying its own org claim (`DEFAULT_ORG_ROLES`).
    default_org_roles: frozenset[str] = frozenset()
    # `sub` values, or emails the provider verified, made org `admin` when the
    # token was placed in `default_org_id` by the fallback (`ADMIN_SUBJECTS`).
    admin_subjects: tuple[str, ...] = ()

    def map_claims(self, claims: Mapping[str, Any]) -> Principal:
        """Convert verified JWT `claims` into a `Principal`.

        Raises:
            AuthenticationError: If the subject (`sub`) claim is missing or blank.
            MissingOrganizationError: If the tenant (`org_id`) claim is missing or blank
                and no `default_org_id` applies.
        """
        user_key = self.user_id_claim.strip() or "sub"
        user_id = _non_empty_str(lookup_claim(claims, user_key))
        if user_id is None:
            raise AuthenticationError(f"Token missing '{user_key}' claim")

        org_id = self._extract_org_id(claims)
        fallback = org_id is None
        if fallback:
            org_id = self._fallback_org_id(claims)
        if org_id is None:
            raise MissingOrganizationError("Token missing organization context ('org_id')")

        roles = self._extract_roles(claims, org_id=org_id)
        if fallback:
            roles = roles | self.default_org_roles
            if self._is_admin_subject(user_id, claims):
                roles = roles | {"admin"}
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
        for key in parse_claim_keys(self.org_id_claim, DEFAULT_ORG_ID_CLAIMS):
            raw = lookup_claim(claims, key)
            if isinstance(raw, Mapping):
                resolved = _non_empty_str(raw.get("id"))
            else:
                resolved = _non_empty_str(raw)
            if resolved is not None:
                return resolved
        return None

    def _fallback_org_id(self, claims: Mapping[str, Any]) -> str | None:
        """`default_org_id` for a token without an org claim, unless its role
        grants name some other organization: a token scoped elsewhere is never
        moved into the default one."""
        default = _non_empty_str(self.default_org_id)
        if default is None:
            return None
        grant_orgs = role_grant_orgs(claims, self.roles_claim)
        if grant_orgs and grant_orgs != {default}:
            return None
        return default

    def _is_admin_subject(self, user_id: str, claims: Mapping[str, Any]) -> bool:
        """`sub` matches exactly; an email only when the provider verified it."""
        if not self.admin_subjects:
            return False
        if user_id in self.admin_subjects:
            return True
        email = _non_empty_str(claims.get("email"))
        verified = claims.get("email_verified")
        if email is None or not (verified is True or verified == "true"):
            return False
        email = email.casefold()
        return any(entry.casefold() == email for entry in self.admin_subjects)

    def _extract_roles(self, claims: Mapping[str, Any], *, org_id: str) -> frozenset[str]:
        for key in parse_claim_keys(self.roles_claim, DEFAULT_ROLES_CLAIMS):
            coerced = _coerce_roles(lookup_claim(claims, key), org_id=org_id)
            if coerced:
                return self._apply_role_map(coerced)
        return frozenset()

    def _apply_role_map(self, roles: frozenset[str]) -> frozenset[str]:
        if not self.role_map:
            return roles
        mapped: set[str] = set()
        for role in roles:
            alias = _non_empty_str(self.role_map.get(role))
            mapped.add(alias if alias is not None else role)
        return frozenset(mapped)
