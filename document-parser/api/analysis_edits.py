"""Analysis editor API: load, preview, save, and history."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends

from api import deps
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
from domain.analysis_editing import CommandActivation, EditCommand
from domain.authorization import AccessScope, Action, Resource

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
        chunks_stale=snapshot.chunks_stale,
    )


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
    service: deps.AnalysisEditServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
    analysis_id: deps.AnalysisIdQuery = None,
) -> AnalysisEditorResponse:
    return await _to_editor_response(await service.load_editor(doc_id, analysis_id, scope=scope))


@router.post("/{doc_id}/analysis-edits/preview", response_model=AnalysisEditorResponse)
async def preview_edits(
    doc_id: str,
    body: AnalysisEditRequest,
    service: deps.AnalysisEditServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
    analysis_id: deps.AnalysisIdQuery = None,
) -> AnalysisEditorResponse:
    return await _to_editor_response(
        await service.preview(doc_id, _to_edit_commands(body), analysis_id, scope=scope)
    )


@router.get(
    "/{doc_id}/analysis-edits/history",
    response_model=list[AnalysisEditHistoryEntryResponse],
)
async def edit_history(
    doc_id: str,
    service: deps.AnalysisEditServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
    analysis_id: deps.AnalysisIdQuery = None,
) -> list[AnalysisEditHistoryEntryResponse]:
    entries = await service.list_history_entries(doc_id, analysis_id, scope=scope)
    return [_to_history_entry(entry) for entry in entries]


@router.patch(
    "/{doc_id}/analysis-edits/history/{sequence}",
    response_model=AnalysisEditorResponse,
)
async def set_edit_active(
    doc_id: str,
    sequence: int,
    body: AnalysisEditHistoryActionRequest,
    service: deps.AnalysisEditServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
    analysis_id: deps.AnalysisIdQuery = None,
) -> AnalysisEditorResponse:
    return await _to_editor_response(
        await service.set_command_active(
            doc_id,
            CommandActivation(sequence, body.active),
            body.expected_applied_through_sequence,
            analysis_id,
            scope=scope,
        )
    )


@router.post("/{doc_id}/analysis-edits", response_model=AnalysisEditSaveResponse)
async def save_edits(
    doc_id: str,
    body: AnalysisEditRequest,
    service: deps.AnalysisEditServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
    analysis_id: deps.AnalysisIdQuery = None,
) -> AnalysisEditSaveResponse:
    snapshot = await service.save(
        doc_id,
        _to_edit_commands(body),
        body.expected_applied_through_sequence,
        analysis_id,
        scope=scope,
    )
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
        chunks_stale=snapshot.chunks_stale,
        editor=await _to_editor_response(snapshot),
        history=history,
    )
