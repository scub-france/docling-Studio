"""Stores API router — CRUD on ingestion targets (#251)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Response

from api import deps
from api.schemas import (
    StoreConfigResponse,
    StoreCreateRequest,
    StoreDocEntryResponse,
    StoreInfoResponse,
    StoreResponse,
    StoreTestConnectionResponse,
    StoreUpdateRequest,
)
from domain.authorization import Action, Resource
from domain.value_objects import StoreKind
from services.store_service import (
    StoreChanges,
    StoreDraft,
    StoreValidationError,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/stores", tags=["stores"])

# Reads require `store:read`; writes and connection tests require `store:manage`.
_STORE_READ = [Depends(deps.RequirePermission(Action.READ, Resource.STORE))]
_ADMIN_ONLY = [Depends(deps.RequirePermission(Action.MANAGE, Resource.STORE))]


def _parse_kind(value: str) -> StoreKind:
    try:
        return StoreKind(value)
    except ValueError as exc:
        valid = ", ".join(k.value for k in StoreKind)
        raise StoreValidationError(f"Unknown store kind '{value}'. Valid kinds: {valid}.") from exc


def _store_to_response(store) -> StoreResponse:
    return StoreResponse(
        id=store.id,
        name=store.name,
        slug=store.slug,
        kind=store.kind.value,
        embedder=store.embedder,
        is_default=store.is_default,
        config=StoreConfigResponse.from_config(store.config or {}),
        connection_uri=store.connection_uri,
        connection_username=store.connection_username,
        # #279 — never serialise the plaintext password. The boolean
        # indicator is what the form uses to render "•••• (unchanged)".
        has_connection_password=store.has_connection_password,
        created_at=str(store.created_at),
    )


def _info_to_response(view) -> StoreInfoResponse:
    return StoreInfoResponse(
        name=view.name,
        slug=view.slug,
        type=view.kind,
        embedder=view.embedder,
        is_default=view.is_default,
        document_count=view.document_count,
        chunk_count=view.chunk_count,
        connected=view.connected,
        error_message=view.error_message,
    )


def _doc_entry_to_response(entry) -> StoreDocEntryResponse:
    return StoreDocEntryResponse(
        doc_id=entry.doc_id,
        filename=entry.filename,
        state=entry.state,
        chunk_count=entry.chunk_count,
        pushed_at=entry.pushed_at,
    )


@router.get("", response_model=list[StoreInfoResponse], dependencies=_STORE_READ)
async def list_stores(service: deps.StoreServiceDep) -> list[StoreInfoResponse]:
    views = await service.list_stores()
    return [_info_to_response(v) for v in views]


@router.post("", response_model=StoreResponse, status_code=201, dependencies=_ADMIN_ONLY)
async def create_store(
    payload: StoreCreateRequest,
    service: deps.StoreServiceDep,
) -> StoreResponse:
    kind = _parse_kind(payload.kind)
    store = await service.create_store(
        StoreDraft(
            name=payload.name,
            slug=payload.slug,
            kind=kind,
            embedder=payload.embedder,
            config=payload.config,
            is_default=payload.is_default,
            connection_uri=payload.connection_uri,
            connection_username=payload.connection_username,
            connection_password=payload.connection_password,
        )
    )
    return _store_to_response(store)


@router.get("/{slug}", response_model=StoreResponse, dependencies=_STORE_READ)
async def get_store(slug: str, service: deps.StoreServiceDep) -> StoreResponse:
    store = await service.get_by_slug(slug)
    return _store_to_response(store)


@router.patch("/{slug}", response_model=StoreResponse, dependencies=_ADMIN_ONLY)
async def update_store(
    slug: str,
    payload: StoreUpdateRequest,
    service: deps.StoreServiceDep,
) -> StoreResponse:
    kind = _parse_kind(payload.kind) if payload.kind is not None else None
    store = await service.update_store(
        slug,
        StoreChanges(
            name=payload.name,
            new_slug=payload.slug,
            kind=kind,
            embedder=payload.embedder,
            config=payload.config,
            is_default=payload.is_default,
            connection_uri=payload.connection_uri,
            connection_username=payload.connection_username,
            connection_password=payload.connection_password,
        ),
    )
    return _store_to_response(store)


@router.post(
    "/{slug}/test-connection", response_model=StoreTestConnectionResponse, dependencies=_ADMIN_ONLY
)
async def test_store_connection(
    slug: str,
    service: deps.StoreServiceDep,
) -> StoreTestConnectionResponse:
    """Probe the store's backend (#279).

    Returns `{ok: true}` when the underlying driver can verify
    connectivity, `{ok: false, errorMessage: "..."}` otherwise. The
    endpoint is intentionally always 200 — the boolean carries the
    result. Callers should not infer "backend down" from a non-2xx
    here (that would imply a server-side error, not a connection
    failure).
    """
    # Surface 404 if the slug is unknown — keeps parity with the
    # other store endpoints.
    await service.get_by_slug(slug)
    ok, error_message = await service.test_connection(slug)
    return StoreTestConnectionResponse(ok=ok, error_message=error_message)


@router.delete("/{slug}", status_code=204, dependencies=_ADMIN_ONLY)
async def delete_store(slug: str, service: deps.StoreServiceDep) -> Response:
    await service.delete_store(slug)
    return Response(status_code=204)


@router.get(
    "/{slug}/documents", response_model=list[StoreDocEntryResponse], dependencies=_STORE_READ
)
async def list_store_documents(
    slug: str,
    service: deps.StoreServiceDep,
) -> list[StoreDocEntryResponse]:
    entries = await service.list_documents(slug)
    return [_doc_entry_to_response(e) for e in entries]


@router.delete("/{slug}/documents/{doc_id}", status_code=204, dependencies=_ADMIN_ONLY)
async def remove_store_document(
    slug: str,
    doc_id: str,
    service: deps.StoreServiceDep,
) -> Response:
    await service.remove_document(slug, doc_id)
    return Response(status_code=204)
