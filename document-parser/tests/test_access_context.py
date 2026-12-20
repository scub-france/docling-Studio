"""Unit and ASGI integration tests for `domain.access_context` propagation."""

from __future__ import annotations

import asyncio
import hashlib
from typing import TYPE_CHECKING

import pytest
from fastapi import BackgroundTasks, FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from api.access_policy import API_ROUTE_POLICIES, PermissionRoutePolicy
from api.middleware import AccessPolicyMiddleware
from domain.access_context import (
    UnboundAccessScopeError,
    bind_access_scope,
    current_access_scope,
    require_current_scope,
    reset_access_scope,
    safe_org_segment,
    set_access_scope,
    system_access_scope,
    unbind_access_scope,
)
from domain.authorization import (
    ALL_PERMISSIONS,
    EDITOR_PERMISSIONS,
    VIEWER_PERMISSIONS,
    AccessScope,
    Action,
    Permission,
    RbacAuthorizer,
    Resource,
)
from domain.identity import Principal
from tests.app_state import wire_state

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


def _scope(org_id: str, user_id: str = "u-1") -> AccessScope:
    return AccessScope(
        org_id=org_id,
        user_id=user_id,
        subject_key=user_id,
        roles=frozenset({"editor"}),
        permissions=EDITOR_PERMISSIONS,
        auth_mode="oidc",
    )


class TestAccessContextPrimitives:
    def test_require_current_scope_raises_when_unbound(self) -> None:
        with unbind_access_scope():
            assert current_access_scope() is None
            with pytest.raises(UnboundAccessScopeError, match="No AccessScope is bound"):
                require_current_scope()

    def test_bind_access_scope_sets_and_resets_even_on_exception(self) -> None:
        outer = _scope("org-outer", "u-outer")
        inner = _scope("org-inner", "u-inner")

        with bind_access_scope(outer):
            assert require_current_scope() == outer
            with pytest.raises(ValueError, match="boom"), bind_access_scope(inner):
                assert require_current_scope() == inner
                raise ValueError("boom")
            assert require_current_scope() == outer

    def test_unbind_access_scope_masks_outer_and_restores_on_exit(self) -> None:
        outer = _scope("org-outer", "u-outer")
        with bind_access_scope(outer):
            assert current_access_scope() == outer
            with unbind_access_scope():
                assert current_access_scope() is None
            assert current_access_scope() == outer

    def test_set_and_reset_access_scope_tokens(self) -> None:
        target = _scope("org-token", "u-token")
        before = current_access_scope()
        token = set_access_scope(target)
        try:
            assert current_access_scope() == target
        finally:
            reset_access_scope(token)
        assert current_access_scope() == before

    def test_system_access_scope_binds_system_default(self) -> None:
        with unbind_access_scope():
            with system_access_scope() as default_scope:
                assert default_scope == AccessScope.system_default()
                assert require_current_scope() == default_scope
                assert default_scope.permissions == ALL_PERMISSIONS

            restricted_perms = frozenset({Permission(Resource.DOCUMENT, Action.READ)})
            with system_access_scope(
                org_id="org-cli",
                user_id="cli-worker",
                permissions=restricted_perms,
            ) as custom_scope:
                assert custom_scope.org_id == "org-cli"
                assert custom_scope.user_id == "cli-worker"
                assert custom_scope.permissions == restricted_perms
                assert require_current_scope() == custom_scope

            assert current_access_scope() is None


class TestAsyncAndThreadPropagation:
    async def test_create_task_retains_creation_time_scope_after_spawner_exits(self) -> None:
        scope_alpha = _scope("org-alpha", "u-alpha")
        started = asyncio.Event()
        release = asyncio.Event()
        observed: list[str] = []

        async def _worker() -> None:
            started.set()
            await release.wait()
            observed.append(require_current_scope().org_id)

        with bind_access_scope(scope_alpha):
            task = asyncio.create_task(_worker())
            await started.wait()

        # Outer scope has exited; switch to a completely different scope before releasing.
        with bind_access_scope(_scope("org-other", "u-other")):
            release.set()
            await task

        assert observed == ["org-alpha"]

    async def test_to_thread_inherits_active_access_scope(self) -> None:
        scope_beta = _scope("org-beta", "u-beta")

        def _read_in_thread() -> tuple[str, str]:
            bound = require_current_scope()
            return bound.org_id, bound.user_id

        with bind_access_scope(scope_beta):
            result = await asyncio.to_thread(_read_in_thread)

        assert result == ("org-beta", "u-beta")

    async def test_concurrent_gather_tasks_never_bleed_across_orgs(self) -> None:
        async def _run_tenant(org_id: str, user_id: str) -> list[str]:
            seen: list[str] = []
            with bind_access_scope(_scope(org_id, user_id)):
                for _ in range(10):
                    seen.append(require_current_scope().org_id)
                    await asyncio.sleep(0)
            return seen

        alpha_seen, beta_seen = await asyncio.gather(
            _run_tenant("org-alpha", "u-alice"),
            _run_tenant("org-beta", "u-charlie"),
        )
        assert alpha_seen == ["org-alpha"] * 10
        assert beta_seen == ["org-beta"] * 10


class TestPureAsgiStreamingAndBackgroundRetention:
    def test_sse_streaming_response_and_background_task_retain_request_scope(self) -> None:
        """Pure ASGI `AccessPolicyMiddleware` keeps `AccessScope` alive after the handler returns."""
        app = FastAPI()
        app.add_middleware(AccessPolicyMiddleware)

        background_observed: list[str] = []

        class _StaticVerifier:
            async def verify_token(self, token: str | None) -> Principal:
                assert token == "sse-token"
                return Principal(
                    user_id="usr_alice",
                    org_id="org-sse",
                    roles=frozenset({"viewer"}),
                )

        wire_state(
            app,
            token_verifier=_StaticVerifier(),
            authorizer=RbacAuthorizer(auth_mode="oidc"),
        )

        # Route path matches a canonical `document:read` policy entry.
        assert API_ROUTE_POLICIES[("POST", "/api/analyses/{analysis_id}/ask")] == (
            PermissionRoutePolicy(Permission(Resource.DOCUMENT, Action.READ))
        )

        @app.post("/api/analyses/{analysis_id}/ask")
        async def stream_ask(analysis_id: str, background: BackgroundTasks) -> StreamingResponse:
            handler_scope = require_current_scope()
            assert handler_scope.org_id == "org-sse"
            assert handler_scope.permissions == VIEWER_PERMISSIONS

            def _after_response() -> None:
                background_observed.append(require_current_scope().org_id)

            background.add_task(_after_response)

            async def _events() -> AsyncIterator[str]:
                # Runs AFTER `stream_ask` has already returned its StreamingResponse.
                for idx in range(3):
                    await asyncio.sleep(0)
                    bound = require_current_scope()
                    yield f"data: {analysis_id}:{idx}:{bound.org_id}:{bound.user_id}\n\n"

            return StreamingResponse(_events(), media_type="text/event-stream")

        with TestClient(app) as client:
            resp = client.post(
                "/api/analyses/an-42/ask",
                headers={"Authorization": "Bearer sse-token"},
            )

        assert resp.status_code == 200
        lines = [line for line in resp.text.splitlines() if line.startswith("data: ")]
        assert lines == [
            "data: an-42:0:org-sse:usr_alice",
            "data: an-42:1:org-sse:usr_alice",
            "data: an-42:2:org-sse:usr_alice",
        ]
        assert background_observed == ["org-sse"]


class TestSafeOrgSegment:
    @pytest.mark.parametrize(
        "valid_id",
        [
            "default",
            "org-alpha",
            "tenant_01.prod",
            "A",
            "a" * 64,
        ],
    )
    def test_preserves_safe_org_ids_verbatim(self, valid_id: str) -> None:
        assert safe_org_segment(valid_id) == valid_id

    @pytest.mark.parametrize(
        "unsafe_id",
        [
            "",
            ".",
            "..",
            "a/b",
            "org\\x",
            "../etc/passwd",
            "org alpha",
            "org-café",
            "org-alpha\n",
            "x" * 65,
            "x" * 100,
        ],
    )
    def test_hashes_unsafe_or_overlong_org_ids_deterministically(self, unsafe_id: str) -> None:
        expected = f"org_{hashlib.sha256(unsafe_id.encode('utf-8')).hexdigest()[:32]}"
        segment = safe_org_segment(unsafe_id)
        assert segment == expected
        assert segment.startswith("org_")
        assert len(segment) == 36
