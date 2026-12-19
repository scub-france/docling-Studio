"""Unit tests for `infra.auth.claim_mapper.ClaimMapper`."""

from __future__ import annotations

import pytest

from domain.identity import AuthenticationError, MissingOrganizationError, Principal
from infra.auth.claim_mapper import (
    ZITADEL_ORG_ID_CLAIM,
    ZITADEL_PROJECT_ROLES_CLAIM,
    ZITADEL_RESOURCE_OWNER_CLAIM,
    ClaimMapper,
)


class TestStandardClaimMapper:
    def test_maps_direct_org_id_roles_and_identity_fields(self) -> None:
        mapper = ClaimMapper(preset="standard")
        principal = mapper.map_claims(
            {
                "sub": "usr_alice",
                "org_id": "org-alpha",
                "roles": ["admin", "editor"],
                "email": "alice@alpha.example",
                "name": "Alice Admin",
                "iss": "https://idp.alpha.example",
            }
        )

        assert principal == Principal(
            user_id="usr_alice",
            org_id="org-alpha",
            roles=frozenset({"admin", "editor"}),
            email="alice@alpha.example",
            display_name="Alice Admin",
            issuer="https://idp.alpha.example",
        )
        assert principal.subject_key == "https://idp.alpha.example|usr_alice"

    def test_falls_back_to_nested_organization_dict_and_groups(self) -> None:
        mapper = ClaimMapper(preset="standard")
        principal = mapper.map_claims(
            {
                "sub": "usr_bob",
                "organization": {"id": "org-nested", "name": "Nested Corp"},
                "groups": ["viewer", "auditor"],
                "preferred_username": "bobby",
            }
        )

        assert principal.user_id == "usr_bob"
        assert principal.org_id == "org-nested"
        assert principal.roles == frozenset({"viewer", "auditor"})
        assert principal.display_name == "bobby"
        assert principal.email is None
        assert principal.issuer is None

    def test_falls_back_to_organization_string_and_string_roles(self) -> None:
        mapper = ClaimMapper(preset="standard")
        principal = mapper.map_claims(
            {
                "sub": "usr_carol",
                "organization": "org-plain",
                "roles": "admin, editor viewer",
            }
        )

        assert principal.org_id == "org-plain"
        assert principal.roles == frozenset({"admin", "editor", "viewer"})

    def test_empty_roles_falls_back_to_groups_and_defaults_to_empty_frozenset(self) -> None:
        mapper = ClaimMapper(preset="standard")
        with_groups = mapper.map_claims(
            {
                "sub": "usr_1",
                "org_id": "org-1",
                "roles": [],
                "groups": ["member"],
            }
        )
        assert with_groups.roles == frozenset({"member"})

        without_roles = mapper.map_claims({"sub": "usr_2", "org_id": "org-1"})
        assert without_roles.roles == frozenset()

    def test_explicit_claim_key_overrides_take_precedence(self) -> None:
        mapper = ClaimMapper(
            preset="standard",
            org_id_claim="https://acme.example/tenant_id",
            roles_claim="app_metadata.permissions",
            user_id_claim="uid",
        )
        principal = mapper.map_claims(
            {
                "uid": "custom-user-7",
                "sub": "ignored-sub",
                "org_id": "ignored-org",
                "https://acme.example/tenant_id": "tenant-override",
                "app_metadata": {"permissions": ["owner", "billing"]},
            }
        )

        assert principal.user_id == "custom-user-7"
        assert principal.org_id == "tenant-override"
        assert principal.roles == frozenset({"owner", "billing"})

    def test_explicit_org_override_does_not_silently_fallback_to_default_org_id(self) -> None:
        mapper = ClaimMapper(preset="standard", org_id_claim="custom_tenant")
        with pytest.raises(MissingOrganizationError, match="missing organization context"):
            mapper.map_claims({"sub": "usr_1", "org_id": "org-alpha"})


class TestZitadelClaimMapper:
    def test_maps_zitadel_org_and_filters_project_roles_to_resolved_org(self) -> None:
        mapper = ClaimMapper(preset="zitadel")
        principal = mapper.map_claims(
            {
                "sub": "248289761001",
                ZITADEL_ORG_ID_CLAIM: "org-alpha",
                ZITADEL_PROJECT_ROLES_CLAIM: {
                    "admin": {"org-alpha": "alpha.zitadel.cloud"},
                    "editor": {
                        "org-alpha": "alpha.zitadel.cloud",
                        "org-beta": "beta.zitadel.cloud",
                    },
                    "beta_admin": {"org-beta": "beta.zitadel.cloud"},
                },
                "email": "alice@alpha.example",
                "name": "Alice Zitadel",
                "iss": "https://auth.alpha.example",
            }
        )

        assert principal == Principal(
            user_id="248289761001",
            org_id="org-alpha",
            roles=frozenset({"admin", "editor"}),
            email="alice@alpha.example",
            display_name="Alice Zitadel",
            issuer="https://auth.alpha.example",
        )

    def test_zitadel_tolerates_plain_list_roles_and_non_dict_role_values(self) -> None:
        mapper = ClaimMapper(preset="zitadel")

        from_list = mapper.map_claims(
            {
                "sub": "u-list",
                ZITADEL_ORG_ID_CLAIM: "org-alpha",
                ZITADEL_PROJECT_ROLES_CLAIM: ["admin", "viewer"],
            }
        )
        assert from_list.roles == frozenset({"admin", "viewer"})

        from_non_dict_scope = mapper.map_claims(
            {
                "sub": "u-scalar",
                ZITADEL_RESOURCE_OWNER_CLAIM: "org-owner",
                ZITADEL_PROJECT_ROLES_CLAIM: {
                    "global_reader": "enabled",
                    "disabled_role": False,
                },
            }
        )
        assert from_non_dict_scope.org_id == "org-owner"
        assert from_non_dict_scope.roles == frozenset({"global_reader"})

    def test_zitadel_preset_rejects_token_with_only_standard_org_id(self) -> None:
        mapper = ClaimMapper(preset="zitadel")
        with pytest.raises(MissingOrganizationError, match="missing organization context"):
            mapper.map_claims({"sub": "usr_1", "org_id": "org-alpha"})


class TestClaimMapperValidationErrors:
    @pytest.mark.parametrize("bad_sub", [None, "", "   ", 12345])
    def test_missing_or_invalid_sub_raises_authentication_error_401(self, bad_sub: object) -> None:
        mapper = ClaimMapper()
        claims: dict[str, object] = {"org_id": "org-alpha"}
        if bad_sub is not None:
            claims["sub"] = bad_sub

        with pytest.raises(AuthenticationError, match="Token missing 'sub' claim") as exc_info:
            mapper.map_claims(claims)

        assert not isinstance(exc_info.value, MissingOrganizationError)
        assert exc_info.value.http_status == 401

    @pytest.mark.parametrize(
        "claims",
        [
            {"sub": "usr_1"},
            {"sub": "usr_1", "org_id": "   "},
            {"sub": "usr_1", "organization": {}},
            {"sub": "usr_1", "organization": {"id": ""}},
        ],
    )
    def test_missing_org_id_raises_missing_organization_error_403(
        self, claims: dict[str, object]
    ) -> None:
        mapper = ClaimMapper()
        with pytest.raises(
            MissingOrganizationError,
            match=r"Token missing organization context \('org_id'\)",
        ) as exc_info:
            mapper.map_claims(claims)

        assert exc_info.value.http_status == 403

    def test_invalid_preset_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Unsupported claim preset"):
            ClaimMapper(preset="keycloak")  # type: ignore[arg-type]
