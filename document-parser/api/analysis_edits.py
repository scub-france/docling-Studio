"""Analysis editor API: load, preview, save, and history."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Header, Response

from api import deps  # noqa: TC001
from api.schemas import (
    AnalysisEditHistoryActionRequest,
    AnalysisEditHistoryEntryResponse,
    AnalysisEditorModelResponse,
    AnalysisEditorResponse,
    AnalysisEditRequest,
    AnalysisEditSaveResponse,
    AnalysisResponse,
    EditorTreeNodeResponse,
)
from domain.analysis_editing import (
    AnalysisEditError,
    CommandActivation,
    EditCommand,
    ExpectedHeadRevision,
    format_head_etag,
    normalize_head_edit_token,
    parse_if_match,
)

if TYPE_CHECKING:
    from domain.analysis_editing import EditorTreeNode

router = APIRouter(prefix="/api/documents", tags=["analysis-editor"])


def _to_tree_node_response(node: EditorTreeNode) -> EditorTreeNodeResponse:
    return EditorTreeNodeResponse(
        element_id=node.element_id,
        type=node.type,
        label=node.label,
        children=[_to_tree_node_response(child) for child in node.children],
    )


async def _to_editor_response(snapshot) -> AnalysisEditorResponse:
    """Built in a worker thread: one Pydantic object per element and tree node
    is tens of thousands on a long document, too much for the event loop."""
    return await asyncio.to_thread(_build_editor_response, snapshot)


def _build_editor_response(snapshot) -> AnalysisEditorResponse:
    return AnalysisEditorResponse(
        # The projector writes this JSON on every projection, cached or not,
        # so it always has the shape the model declares.
        model=AnalysisEditorModelResponse.model_validate(snapshot.projection.read_editor_model()),
        tree=[_to_tree_node_response(node) for node in snapshot.projection.tree],
        reading_order=[element.id for element in snapshot.projection.elements],
        result=AnalysisResponse.from_job(snapshot.job),
        applied_through_sequence=snapshot.applied_through_sequence,
        head_edit_id=snapshot.head_edit_id,
        chunks_stale=snapshot.chunks_stale,
    )


def _resolve_expected_head(
    body: AnalysisEditRequest | AnalysisEditHistoryActionRequest,
    if_match: str | None,
) -> ExpectedHeadRevision | None:
    """Resolve optimistic revision precondition from `If-Match` and/or `expectedHeadEditId`."""
    header_supplied = False
    header_token: str | None = None
    if if_match is not None and if_match.strip():
        is_wildcard, tokens = parse_if_match(if_match)
        if not is_wildcard and tokens:
            header_supplied = True
            header_token = tokens[0]

    body_supplied = "expected_head_edit_id" in body.model_fields_set
    body_token = normalize_head_edit_token(body.expected_head_edit_id) if body_supplied else None

    if header_supplied and body_supplied and header_token != body_token:
        raise AnalysisEditError("If-Match header and expectedHeadEditId do not match")
    if header_supplied:
        return ExpectedHeadRevision(header_token)
    if body_supplied:
        return ExpectedHeadRevision(body_token)
    return None


def _to_history_entry(entry) -> AnalysisEditHistoryEntryResponse:
    record = entry.record
    return AnalysisEditHistoryEntryResponse(
        id=record.id,
        sequence=record.sequence,
        command_version=record.command.command_version,
        command_type=record.command.command_type,
        payload=record.command.payload,
        command_hash=record.command_hash,
        created_at=str(record.created_at),
        active=entry.active,
        created_by_user_id=record.created_by_user_id,
        created_by_name=record.created_by_name,
    )


def _to_edit_commands(body: AnalysisEditRequest) -> list[EditCommand]:
    """Each command's payload is its request fields, every key present (null
    where unset); the model of each type is the only definition of its fields."""
    return [
        EditCommand(
            command_type=command.type,
            payload=command.model_dump(by_alias=True, exclude={"type"}),
        )
        for command in body.commands
    ]


@router.get("/{doc_id}/analysis-editor", response_model=AnalysisEditorResponse)
async def load_editor(
    doc_id: str,
    response: Response,
    service: deps.AnalysisEditServiceDep,
    analysis_id: deps.AnalysisIdQuery = None,
) -> AnalysisEditorResponse:
    snapshot = await service.load_editor(doc_id, analysis_id)
    response.headers["ETag"] = format_head_etag(snapshot.head_edit_id)
    return await _to_editor_response(snapshot)


@router.post("/{doc_id}/analysis-edits/preview", response_model=AnalysisEditorResponse)
async def preview_edits(
    doc_id: str,
    body: AnalysisEditRequest,
    service: deps.AnalysisEditServiceDep,
    analysis_id: deps.AnalysisIdQuery = None,
) -> AnalysisEditorResponse:
    return await _to_editor_response(
        await service.preview(doc_id, _to_edit_commands(body), analysis_id)
    )


@router.get(
    "/{doc_id}/analysis-edits/history",
    response_model=list[AnalysisEditHistoryEntryResponse],
)
async def edit_history(
    doc_id: str,
    service: deps.AnalysisEditServiceDep,
    analysis_id: deps.AnalysisIdQuery = None,
) -> list[AnalysisEditHistoryEntryResponse]:
    entries = await service.list_history_entries(doc_id, analysis_id)
    return [_to_history_entry(entry) for entry in entries]


@router.patch("/{doc_id}/analysis-edits/history/{sequence}", response_model=AnalysisEditorResponse)
async def set_edit_active(
    doc_id: str,
    sequence: int,
    body: AnalysisEditHistoryActionRequest,
    response: Response,
    service: deps.AnalysisEditServiceDep,
    analysis_id: deps.AnalysisIdQuery = None,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> AnalysisEditorResponse:
    snapshot = await service.set_command_active(
        doc_id,
        CommandActivation(sequence, body.active),
        body.expected_applied_through_sequence,
        analysis_id,
        expected_head=_resolve_expected_head(body, if_match),
    )
    response.headers["ETag"] = format_head_etag(snapshot.head_edit_id)
    return await _to_editor_response(snapshot)


@router.post("/{doc_id}/analysis-edits", response_model=AnalysisEditSaveResponse)
async def save_edits(
    doc_id: str,
    body: AnalysisEditRequest,
    response: Response,
    service: deps.AnalysisEditServiceDep,
    analysis_id: deps.AnalysisIdQuery = None,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> AnalysisEditSaveResponse:
    snapshot = await service.save(
        doc_id,
        _to_edit_commands(body),
        body.expected_applied_through_sequence,
        analysis_id,
        expected_head=_resolve_expected_head(body, if_match),
    )
    response.headers["ETag"] = format_head_etag(snapshot.head_edit_id)
    # The editor state and the history come from what the save already
    # holds: the client shows them without reading them again.
    history = (
        [_to_history_entry(entry) for entry in snapshot.history]
        if snapshot.history is not None
        else None
    )
    return AnalysisEditSaveResponse(
        result=AnalysisResponse.from_job(snapshot.job),
        base_analysis_id=snapshot.base_analysis_id,
        applied_through_sequence=snapshot.applied_through_sequence,
        head_edit_id=snapshot.head_edit_id,
        chunks_stale=snapshot.chunks_stale,
        editor=await _to_editor_response(snapshot),
        history=history,
    )
