"""Unit tests for domain identity primitives and auth ports."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import get_args

import pytest

from domain.identity import (
    AuthenticationError,
    AuthMode,
    ClaimPreset,
    MissingOrganizationError,
    Principal,
    RequestCredentials,
)
from domain.ports import RequestAuthenticator, TokenVerifier


class TestDomainIdentity:
    def test_literal_modes_and_presets(self) -> None:
        assert get_args(AuthMode) == ("disabled", "fake-oidc", "oidc")
        assert get_args(ClaimPreset) == ("standard", "zitadel")

    def test_authentication_errors_carry_expected_http_status(self) -> None:
        auth_err = AuthenticationError("token expired")
        assert isinstance(auth_err, Exception)
        assert auth_err.http_status == 401
        assert str(auth_err) == "token expired"

        org_err = MissingOrganizationError("missing org_id claim")
        assert isinstance(org_err, AuthenticationError)
        assert org_err.http_status == 403
        assert str(org_err) == "missing org_id claim"

    def test_principal_defaults_immutability_and_subject_key(self) -> None:
        local_principal = Principal(user_id="user-42", org_id="org-acme")
        assert local_principal.roles == frozenset()
        assert local_principal.email is None
        assert local_principal.display_name is None
        assert local_principal.issuer is None
        assert local_principal.subject_key == "user-42"

        federated = Principal(
            user_id="sub-99",
            org_id="org-acme",
            roles=frozenset({"admin", "editor"}),
            email="alice@acme.example",
            display_name="Alice",
            issuer="https://idp.acme.example",
        )
        assert federated.subject_key == "https://idp.acme.example|sub-99"

        with pytest.raises(FrozenInstanceError):
            federated.org_id = "other-org"  # type: ignore[misc]

    def test_principal_system_default(self) -> None:
        default_principal = Principal.system_default()
        assert default_principal == Principal(
            user_id="system",
            org_id="default",
            roles=frozenset(),
        )
        assert default_principal.subject_key == "system"

        custom = Principal.system_default(org_id="tenant-a", user_id="cli-worker")
        assert custom.org_id == "tenant-a"
        assert custom.user_id == "cli-worker"

    def test_request_credentials_header_lookup_is_case_insensitive(self) -> None:
        creds = RequestCredentials(
            bearer_token="tok-123",
            headers={"X-Forwarded-User": "alice", "X-Forwarded-Org": "org-alpha"},
        )
        assert creds.bearer_token == "tok-123"
        assert creds.header("x-forwarded-user") == "alice"
        assert creds.header("X-FORWARDED-ORG") == "org-alpha"
        assert creds.header("X-Missing") is None

    def test_auth_ports_are_runtime_checkable(self) -> None:
        class _TokenStub:
            async def verify_token(self, token: str | None) -> Principal:
                del token
                return Principal.system_default()

        class _AuthStub:
            async def authenticate(self, credentials: RequestCredentials) -> Principal:
                del credentials
                return Principal.system_default()

        assert isinstance(_TokenStub(), TokenVerifier)
        assert isinstance(_AuthStub(), RequestAuthenticator)
