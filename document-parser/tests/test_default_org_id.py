"""`DEFAULT_ORG_ID`: single-organization OIDC logins without an org claim.

Unset, a token without an organization claim still fails closed (403). Set, it
lands in the configured organization, unless the token names an organization
of its own: an explicit claim always wins and is never widened.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bootstrap.factories import build_auth_components
from bootstrap.mcp_mount import build_mcp_resource_auth
from domain.authorization import RbacAuthorizer
from domain.identity import (
    AuthenticationError,
    MissingOrganizationError,
    RequestCredentials,
    ScopedApiKey,
    generate_api_key_secret,
)
from infra.auth import ApiKeyAuthenticator
from infra.auth.claim_mapper import ClaimMapper
from infra.settings import Settings

if TYPE_CHECKING:
    from infra.auth.mcp_resource import McpClaimMapper

TEAM = "team"
ISSUER = "https://idp.example.test"
RESOURCE = "https://studio.example.test/mcp"


def _oidc(**overrides) -> Settings:
    return Settings(auth_mode="oidc", oidc_issuer_url=ISSUER, **overrides)


class TestClaimMapperFallback:
    def test_claimless_token_rejected_without_default(self) -> None:
        with pytest.raises(MissingOrganizationError):
            ClaimMapper().map_claims({"sub": "usr_a"})

    def test_blank_default_keeps_strict_behaviour(self) -> None:
        with pytest.raises(MissingOrganizationError):
            ClaimMapper(default_org_id="   ").map_claims({"sub": "usr_a"})

    def test_claimless_token_lands_in_default_org(self) -> None:
        principal = ClaimMapper(default_org_id=TEAM).map_claims(
            {"sub": "usr_a", "email": "a@example.test", "iss": ISSUER}
        )
        assert principal.org_id == TEAM
        assert principal.user_id == "usr_a"
        assert principal.email == "a@example.test"

    @pytest.mark.parametrize(
        "claims",
        [
            {"org_id": "org-explicit"},
            {"organization": "org-explicit"},
            {"organization": {"id": "org-explicit"}},
        ],
    )
    def test_explicit_claim_wins_over_default(self, claims) -> None:
        principal = ClaimMapper(default_org_id=TEAM).map_claims({"sub": "usr_a", **claims})
        assert principal.org_id == "org-explicit"

    def test_custom_org_claim_wins_over_default(self) -> None:
        mapper = ClaimMapper(org_id_claim="tenant", default_org_id=TEAM)
        assert mapper.map_claims({"sub": "u", "tenant": "org-x"}).org_id == "org-x"

    def test_role_grants_for_another_org_are_not_moved_into_default(self) -> None:
        mapper = ClaimMapper(default_org_id=TEAM)
        with pytest.raises(MissingOrganizationError):
            mapper.map_claims({"sub": "u", "roles": {"admin": {"org-other": "Other"}}})

    def test_role_grants_for_several_orgs_are_rejected(self) -> None:
        mapper = ClaimMapper(default_org_id=TEAM)
        with pytest.raises(MissingOrganizationError):
            mapper.map_claims(
                {"sub": "u", "roles": {"admin": {TEAM: "Team"}, "editor": {"org-other": "O"}}}
            )

    def test_role_grants_for_the_default_org_keep_their_roles(self) -> None:
        mapper = ClaimMapper(default_org_id=TEAM)
        principal = mapper.map_claims({"sub": "u", "roles": {"admin": {TEAM: "Team"}}})
        assert principal.org_id == TEAM
        assert principal.roles == frozenset({"admin"})

    def test_subject_still_required(self) -> None:
        with pytest.raises(AuthenticationError):
            ClaimMapper(default_org_id=TEAM).map_claims({"email": "a@example.test"})


class TestRolesInSingleOrgMode:
    """Roles come from the token only: the fallback grants an org, never a role."""

    def test_no_roles_claim_grants_no_permission_and_no_admin(self) -> None:
        principal = ClaimMapper(default_org_id=TEAM).map_claims({"sub": "first-user"})
        scope = RbacAuthorizer().resolve_scope(principal)
        assert principal.roles == frozenset()
        assert scope.permissions == frozenset()

    def test_admin_comes_from_the_roles_claim(self) -> None:
        mapper = ClaimMapper(
            roles_claim="realm_access.roles",
            role_map={"studio-admin": "admin"},
            default_org_id=TEAM,
        )
        principal = mapper.map_claims(
            {"sub": "u", "realm_access": {"roles": ["studio-admin", "offline_access"]}}
        )
        scope = RbacAuthorizer(role_map={"studio-admin": "admin"}).resolve_scope(principal)
        assert principal.org_id == TEAM
        assert "admin" in scope.roles
        assert "superadmin" not in scope.roles
        assert not any(p.resource.value == "platform" for p in scope.permissions)


class TestSetting:
    def test_default_is_empty(self) -> None:
        assert Settings().default_org_id == ""

    def test_read_from_env_and_trimmed(self, monkeypatch) -> None:
        monkeypatch.setenv("DEFAULT_ORG_ID", "  team-1  ")
        assert Settings.from_env().default_org_id == "team-1"

    def test_blank_env_is_unset(self, monkeypatch) -> None:
        monkeypatch.setenv("DEFAULT_ORG_ID", "   ")
        assert Settings.from_env().default_org_id == ""

    @pytest.mark.parametrize(
        "value", ["a/b", "..", ".", "../etc", "team one", "équipe", "x" * 65, "a\nb", "org;drop"]
    )
    def test_invalid_value_rejected(self, value) -> None:
        with pytest.raises(ValueError, match="default_org_id"):
            Settings(default_org_id=value)

    def test_invalid_env_fails_at_startup(self, monkeypatch) -> None:
        monkeypatch.setenv("DEFAULT_ORG_ID", "team/../other")
        with pytest.raises(ValueError, match="default_org_id"):
            Settings.from_env()

    @pytest.mark.parametrize("value", ["default", "team", "Org_1.prod-eu", "x" * 64])
    def test_valid_values_accepted(self, value) -> None:
        assert Settings(default_org_id=value).default_org_id == value


class TestApiWiring:
    def _mapper(self, settings: Settings) -> ClaimMapper:
        verifier = build_auth_components(settings).token_verifier
        return verifier._claim_mapper  # type: ignore[attr-defined]

    def test_unset_keeps_strict_mapper(self) -> None:
        mapper = self._mapper(_oidc())
        assert mapper.default_org_id is None
        with pytest.raises(MissingOrganizationError):
            mapper.map_claims({"sub": "u"})

    def test_set_maps_claimless_token(self) -> None:
        mapper = self._mapper(_oidc(default_org_id=TEAM))
        assert mapper.map_claims({"sub": "u"}).org_id == TEAM
        assert mapper.map_claims({"sub": "u", "org_id": "org-x"}).org_id == "org-x"


class _OneKeyRepo:
    def __init__(self, record: ScopedApiKey) -> None:
        self._record = record

    async def find_by_hash(self, digest: str) -> ScopedApiKey | None:
        return self._record if digest == self._record.key_hash else None


class TestApiKeyWithoutOrg:
    @pytest.mark.asyncio
    async def test_api_key_without_org_is_never_defaulted(self) -> None:
        # API keys are minted inside an org; a key without one is rejected even
        # when DEFAULT_ORG_ID is set (the fallback only covers OIDC tokens).
        plaintext, prefix, digest = generate_api_key_secret()
        record = ScopedApiKey(
            id="key_orphan",
            key_prefix=prefix,
            key_hash=digest,
            org_id="  ",
            created_by_user_id="u",
            allowed_permissions=frozenset(),
            name="Orphan",
            created_at=datetime.now(UTC),
        )
        components = build_auth_components(_oidc(default_org_id=TEAM))
        assert components.request_authenticator.api_keys_enabled  # type: ignore[attr-defined]
        auth = ApiKeyAuthenticator(_OneKeyRepo(record))  # type: ignore[arg-type]
        with pytest.raises(MissingOrganizationError):
            await auth.authenticate(RequestCredentials(bearer_token=plaintext))


class TestMcpFallbackChain:
    def _mcp_settings(self, **overrides) -> Settings:
        return replace(
            Settings(),
            mcp_auth_mode="oidc",
            mcp_resource_url=RESOURCE,
            mcp_oidc_issuer_url=ISSUER,
            **overrides,
        )

    def _mapper(self, settings: Settings) -> McpClaimMapper:
        auth = build_mcp_resource_auth(active_settings=settings, api_key_authenticator=object())  # type: ignore[arg-type]
        return auth.verifier._claim_mapper  # type: ignore[attr-defined]

    def test_neither_set_fails_closed(self) -> None:
        s = self._mcp_settings()
        assert s.mcp_effective_single_tenant_org_id == ""
        with pytest.raises(MissingOrganizationError):
            self._mapper(s).map_claims({"sub": "u"})

    def test_falls_back_to_default_org_id(self) -> None:
        s = self._mcp_settings(default_org_id=TEAM)
        assert s.mcp_effective_single_tenant_org_id == TEAM
        assert self._mapper(s).map_claims({"sub": "u"}).org_id == TEAM

    def test_mcp_specific_setting_wins(self) -> None:
        s = self._mcp_settings(default_org_id=TEAM, mcp_single_tenant_org_id="mcp-org")
        assert s.mcp_effective_single_tenant_org_id == "mcp-org"
        assert self._mapper(s).map_claims({"sub": "u"}).org_id == "mcp-org"

    def test_legacy_variable_alone_still_works(self) -> None:
        s = self._mcp_settings(mcp_single_tenant_org_id="legacy")
        assert self._mapper(s).map_claims({"sub": "u"}).org_id == "legacy"

    def test_explicit_claim_wins_on_mcp(self) -> None:
        s = self._mcp_settings(default_org_id=TEAM)
        assert self._mapper(s).map_claims({"sub": "u", "org_id": "org-x"}).org_id == "org-x"


class TestDefaultOrgRolesAndAdminSubjects:
    def _mapper(self, **overrides) -> ClaimMapper:
        values = {"default_org_id": TEAM, "default_org_roles": frozenset({"editor"})}
        values.update(overrides)
        return ClaimMapper(**values)

    def test_roles_granted_to_fallback_tokens(self) -> None:
        principal = self._mapper().map_claims({"sub": "u"})
        assert principal.org_id == TEAM
        assert principal.roles == frozenset({"editor"})

    def test_roles_added_to_the_token_roles(self) -> None:
        principal = self._mapper().map_claims({"sub": "u", "roles": ["viewer"]})
        assert principal.roles == frozenset({"viewer", "editor"})

    def test_explicit_claim_tokens_get_no_default_roles_nor_admin(self) -> None:
        mapper = self._mapper(admin_subjects=("u",))
        principal = mapper.map_claims({"sub": "u", "org_id": "org-x"})
        assert principal.org_id == "org-x"
        assert principal.roles == frozenset()
        principal = mapper.map_claims({"sub": "u", "org_id": TEAM, "roles": ["viewer"]})
        assert principal.roles == frozenset({"viewer"})

    def test_admin_via_sub(self) -> None:
        mapper = self._mapper(admin_subjects=("boss",))
        assert mapper.map_claims({"sub": "boss"}).roles == frozenset({"editor", "admin"})
        assert mapper.map_claims({"sub": "Boss"}).roles == frozenset({"editor"})

    def test_admin_via_verified_email_case_insensitive(self) -> None:
        mapper = self._mapper(admin_subjects=("Boss@Example.test",))
        for verified in (True, "true"):
            principal = mapper.map_claims(
                {"sub": "1234", "email": "boss@example.TEST", "email_verified": verified}
            )
            assert "admin" in principal.roles

    @pytest.mark.parametrize("verified", [None, False, "false", "yes", 1])
    def test_unverified_email_is_not_admin(self, verified) -> None:
        mapper = self._mapper(admin_subjects=("boss@example.test",))
        claims = {"sub": "1234", "email": "boss@example.test"}
        if verified is not None:
            claims["email_verified"] = verified
        assert "admin" not in mapper.map_claims(claims).roles

    def test_admin_resolves_to_org_admin_not_platform(self) -> None:
        principal = self._mapper(admin_subjects=("boss",)).map_claims({"sub": "boss"})
        scope = RbacAuthorizer().resolve_scope(principal)
        assert "admin" in scope.roles
        assert "superadmin" not in scope.roles
        assert not any(p.resource.value == "platform" for p in scope.permissions)


class TestDefaultOrgRolesSettings:
    def test_env_parsing(self, monkeypatch) -> None:
        monkeypatch.setenv("DEFAULT_ORG_ID", TEAM)
        monkeypatch.setenv("DEFAULT_ORG_ROLES", "editor, mcp")
        monkeypatch.setenv("ADMIN_SUBJECTS", "boss@example.test 1234")
        s = Settings.from_env()
        assert s.default_org_roles == ["editor", "mcp"]
        assert s.admin_subjects == ["boss@example.test", "1234"]

    @pytest.mark.parametrize("role", ["admin", "superadmin"])
    def test_privileged_roles_rejected(self, role) -> None:
        with pytest.raises(ValueError, match=f"must not contain '{role}'.*ADMIN_SUBJECTS"):
            Settings(default_org_id=TEAM, default_org_roles=[role], admin_subjects=["boss"])

    def test_unknown_role_rejected(self) -> None:
        with pytest.raises(ValueError, match="unknown role 'owner'"):
            Settings(default_org_id=TEAM, default_org_roles=["owner"], admin_subjects=["boss"])

    def test_admin_subjects_required_with_default_roles(self) -> None:
        with pytest.raises(ValueError, match="ADMIN_SUBJECTS must name at least one admin"):
            Settings(default_org_id=TEAM, default_org_roles=["editor"])

    def test_admin_subjects_required_at_startup(self, monkeypatch) -> None:
        monkeypatch.setenv("DEFAULT_ORG_ID", TEAM)
        monkeypatch.setenv("DEFAULT_ORG_ROLES", "editor")
        with pytest.raises(ValueError, match="ADMIN_SUBJECTS"):
            Settings.from_env()

    def test_ignored_without_default_org_id(self) -> None:
        s = Settings(default_org_roles=["editor"], admin_subjects=[])
        mapper = build_auth_components(replace(s, auth_mode="oidc", oidc_issuer_url=ISSUER))
        claim_mapper = mapper.token_verifier._claim_mapper  # type: ignore[attr-defined]
        assert claim_mapper.default_org_roles == frozenset()
        assert claim_mapper.admin_subjects == ()
        with pytest.raises(MissingOrganizationError):
            claim_mapper.map_claims({"sub": "u"})

    def test_wired_into_the_api_mapper(self) -> None:
        components = build_auth_components(
            _oidc(
                default_org_id=TEAM,
                default_org_roles=["editor"],
                admin_subjects=["boss"],
                oidc_audience="studio",
            )
        )
        mapper = components.token_verifier._claim_mapper  # type: ignore[attr-defined]
        assert mapper.map_claims({"sub": "boss"}).roles == frozenset({"editor", "admin"})
        assert mapper.map_claims({"sub": "u", "org_id": "o"}).roles == frozenset()

    def test_everything_unset_is_strict(self) -> None:
        mapper = build_auth_components(_oidc()).token_verifier._claim_mapper  # type: ignore[attr-defined]
        assert (mapper.default_org_id, mapper.default_org_roles, mapper.admin_subjects) == (
            None,
            frozenset(),
            (),
        )
        with pytest.raises(MissingOrganizationError):
            mapper.map_claims({"sub": "u"})
        assert mapper.map_claims({"sub": "u", "org_id": "o", "roles": ["editor"]}).roles == (
            frozenset({"editor"})
        )


class TestAudienceWarning:
    def test_warns_when_audience_empty(self, caplog) -> None:
        with caplog.at_level("WARNING"):
            build_auth_components(_oidc(default_org_id=TEAM))
        assert "OIDC_AUDIENCE is empty" in caplog.text
        assert "DEFAULT_ORG_ID" in caplog.text

    def test_quiet_with_audience_or_without_default(self, caplog) -> None:
        with caplog.at_level("WARNING"):
            build_auth_components(_oidc(default_org_id=TEAM, oidc_audience="studio"))
            build_auth_components(_oidc())
        assert "OIDC_AUDIENCE is empty" not in caplog.text


class TestMcpRequiredRoleWarning:
    def _build(self, **overrides) -> None:
        s = replace(
            Settings(),
            mcp_auth_mode="oidc",
            mcp_resource_url=RESOURCE,
            mcp_oidc_issuer_url=ISSUER,
            **overrides,
        )
        build_mcp_resource_auth(active_settings=s, api_key_authenticator=object())  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "overrides",
        [{"default_org_id": TEAM}, {"mcp_single_tenant_org_id": "mcp-org"}],
    )
    def test_warns_when_fallback_active_without_role(self, caplog, overrides) -> None:
        with caplog.at_level("WARNING", logger="bootstrap.mcp_mount"):
            self._build(**overrides)
        assert "MCP_REQUIRED_ROLE is empty" in caplog.text

    @pytest.mark.parametrize(
        "overrides",
        [{}, {"default_org_id": TEAM, "mcp_required_role": "mcp"}],
    )
    def test_quiet_with_role_or_without_fallback(self, caplog, overrides) -> None:
        with caplog.at_level("WARNING", logger="bootstrap.mcp_mount"):
            self._build(**overrides)
        assert "MCP_REQUIRED_ROLE is empty" not in caplog.text
