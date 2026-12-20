from __future__ import annotations

import hashlib
import json
import logging
import random
import sqlite3
import threading
from dataclasses import asdict
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from docling_core.types.doc import (
    BoundingBox,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    GroupLabel,
    PageItem,
    ProvenanceItem,
    RefItem,
    Size,
    TableCell,
    TableData,
)

from api.errors import to_http_error
from domain.analysis_editing import (
    AnalysisEditConflictError,
    AnalysisEditError,
    AnalysisEditNotFoundError,
    AnalysisEditUnavailableError,
    CommandActivation,
    EditCommand,
    ProjectedAnalysis,
    resolve_active_edit_commands,
)
from domain.authorization import AccessScope
from domain.models import AnalysisJob, AnalysisStatus, Document
from infra.docling_analysis_engine import DoclingAnalysisEngine
from infra.docling_editor import DoclingDocumentEditor
from infra.docling_pages import extract_pages_detail
from infra.docling_projector import DoclingAnalysisProjector
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from services.analysis_edit_service import ENGINE_VERSION, AnalysisEditService
from services.current_analysis import CurrentAnalysisResolver
from services.export_service import ExportFormat, ExportService
from tests.analysis_state_helpers import set_chunk_source, set_selection

_SCOPE = AccessScope.system_default()


def _current_analysis() -> CurrentAnalysisResolver:
    return CurrentAnalysisResolver(
        state_repo=SqliteDocumentAnalysisRepository(),
        analysis_repo=SqliteAnalysisRepository(),
    )


def _document() -> tuple[str, str, str]:
    doc = DoclingDocument(name="fixture")
    first = doc.add_text(label=DocItemLabel.TEXT, text="First")
    second = doc.add_text(label=DocItemLabel.TEXT, text="Second")
    doc.add_heading(text="Heading", level=1)
    return doc.model_dump_json(), first.self_ref, second.self_ref


def _realistic_document() -> str:
    """Build a text-free structural fixture resembling a parsed document."""
    doc = DoclingDocument(name="structural-fixture")
    doc.pages[1] = PageItem(page_no=1, size=Size(width=600, height=800))
    doc.pages[2] = PageItem(page_no=2, size=Size(width=600, height=800))
    prov = ProvenanceItem(
        page_no=1,
        bbox=BoundingBox(l=10, t=100, r=200, b=50, coord_origin=CoordOrigin.TOPLEFT),
        charspan=(0, 0),
    )
    doc.add_text(label=DocItemLabel.PAGE_HEADER, text="[header]", prov=prov)
    title = doc.add_title(text="[title]", prov=prov)
    section = doc.add_heading(text="[section]", level=1, prov=prov)
    paragraph = doc.add_text(label=DocItemLabel.TEXT, text="[paragraph]", parent=section, prov=prov)
    list_group = doc.add_group(label=GroupLabel.LIST, name="[list]", parent=section)
    doc.add_list_item(text="[item-a]", parent=list_group, prov=prov)
    doc.add_list_item(text="[item-b]", parent=list_group, prov=prov)
    doc.add_table(data=TableData(num_rows=1, num_cols=1, table_cells=[]), parent=section, prov=prov)
    doc.add_picture(parent=section, prov=prov)
    doc.add_text(label=DocItemLabel.PAGE_FOOTER, text="[footer]", prov=prov)
    # Deliberately retain a realistic but incorrect sibling order for repair tests.
    section.children = [
        section.children[-1],
        section.children[0],
        section.children[1],
        section.children[2],
    ]
    assert title and paragraph
    return doc.model_dump_json()


def test_merge_preserves_logical_target_and_validates_round_trip():
    raw, first_ref, second_ref = _document()
    editor = DoclingDocumentEditor()
    result = editor.apply(
        raw,
        base_analysis_id="base",
        commands=[
            EditCommand(
                "mergeText",
                {
                    "elementIds": [f"base:{first_ref}", f"base:{second_ref}"],
                    "separator": " ",
                },
            )
        ],
    )
    assert result.logical_ids[f"base:{first_ref}"] == first_ref
    assert f"base:{second_ref}" not in result.logical_ids
    assert result.document.export_to_markdown().startswith("First Second")


def test_merge_moves_non_adjacent_items_before_merging():
    raw, first_ref, _second_ref = _document()
    third_doc = DoclingDocument.model_validate_json(raw)
    third = third_doc.add_text(label=DocItemLabel.TEXT, text="Third")
    editor = DoclingDocumentEditor()
    result = editor.apply(
        third_doc.model_dump_json(),
        base_analysis_id="base",
        commands=[
            EditCommand(
                "mergeText",
                {
                    "elementIds": [f"base:{first_ref}", f"base:{third.self_ref}"],
                    "separator": " ",
                },
            )
        ],
    )
    assert result.document.export_to_markdown().startswith("First Third")


def test_merge_keeps_reading_order_whatever_the_id_order():
    """#392: ids sent in click order (second, then first) still merge as "First Second"."""
    raw, first_ref, second_ref = _document()
    result = DoclingDocumentEditor().apply(
        raw,
        base_analysis_id="base",
        commands=[
            EditCommand(
                "mergeText",
                {
                    "elementIds": [f"base:{second_ref}", f"base:{first_ref}"],
                    "separator": " ",
                },
            )
        ],
    )
    assert result.document.export_to_markdown().startswith("First Second")
    assert result.logical_ids[f"base:{first_ref}"] == first_ref
    assert f"base:{second_ref}" not in result.logical_ids


def test_merge_moves_text_from_another_parent_before_merging():
    doc = DoclingDocument(name="cross-parent")
    first = doc.add_text(label=DocItemLabel.TEXT, text="[first]")
    section = doc.add_heading(text="[section]", level=1)
    nested = doc.add_text(label=DocItemLabel.TEXT, text="[nested]", parent=section)
    result = DoclingDocumentEditor().apply(
        doc.model_dump_json(),
        base_analysis_id="base",
        commands=[
            EditCommand(
                "mergeText",
                {
                    "elementIds": [f"base:{first.self_ref}", f"base:{nested.self_ref}"],
                    "separator": " ",
                },
            )
        ],
    )
    assert result.document.export_to_markdown().startswith("[first] [nested]")
    result.document.validate_tree(result.document.body, raise_on_error=True)


def test_merge_removes_word_break_hyphen_and_preserves_links():
    doc = DoclingDocument(name="merge")
    first = doc.add_text(label=DocItemLabel.TEXT, text="inter-")
    second = doc.add_text(label=DocItemLabel.TEXT, text="national")
    raw = doc.model_dump_json()
    result = DoclingDocumentEditor().apply(
        raw,
        base_analysis_id="base",
        commands=[
            EditCommand(
                "mergeText",
                {
                    "elementIds": [f"base:{first.self_ref}", f"base:{second.self_ref}"],
                    "separator": " ",
                },
            )
        ],
    )
    merged = next(
        item for item, _ in result.document.iterate_items() if item.self_ref == first.self_ref
    )
    assert merged.text == "international"


def test_heading_can_be_converted_to_text():
    doc = DoclingDocument(name="heading")
    heading = doc.add_heading(text="Body", level=1)
    result = DoclingDocumentEditor().apply(
        doc.model_dump_json(),
        base_analysis_id="base",
        commands=[
            EditCommand(
                "setHeadingLevel",
                {"elementId": f"base:{heading.self_ref}", "level": -1},
            )
        ],
    )
    assert result.document.texts[0].label == DocItemLabel.TEXT


def test_delete_element_uses_docling_tree_deletion():
    raw, first_ref, _second_ref = _document()
    result = DoclingDocumentEditor().apply(
        raw,
        base_analysis_id="base",
        commands=[EditCommand("deleteElement", {"elementId": f"base:{first_ref}"})],
    )
    assert f"base:{first_ref}" not in result.logical_ids
    assert all(
        item.text != "First" for item, _ in result.document.iterate_items() if hasattr(item, "text")
    )


def test_delete_elements_prunes_selected_descendants():
    document = DoclingDocument(name="range-delete")
    first = document.add_text(label=DocItemLabel.TEXT, text="[first]")
    section = document.add_heading(text="[section]", level=1)
    nested = document.add_text(label=DocItemLabel.TEXT, text="[nested]", parent=section)
    result = DoclingDocumentEditor().apply(
        document.model_dump_json(),
        base_analysis_id="base",
        commands=[
            EditCommand(
                "deleteElements",
                {
                    "elementIds": [
                        f"base:{first.self_ref}",
                        f"base:{section.self_ref}",
                        f"base:{nested.self_ref}",
                    ]
                },
            )
        ],
    )
    assert not list(result.document.iterate_items())
    result.document.validate_tree(result.document.body, raise_on_error=True)


def test_delete_elements_of_a_long_document_stays_linear():
    """Deleting every element of 3,000 named once, repeated or nested: identity
    sets, not pairwise checks (about 4 s here pairwise, a fraction of that now)."""
    document = DoclingDocument(name="mass-delete")
    refs = []
    for index in range(300):
        section = document.add_heading(text=f"[section {index}]", level=1)
        refs.append(section.self_ref)
        refs += [
            document.add_text(
                label=DocItemLabel.TEXT, text=f"[{index}.{n}]", parent=section
            ).self_ref
            for n in range(9)
        ]
    element_ids = [f"base:{ref}" for ref in refs + refs[:50]]

    result = DoclingDocumentEditor().apply(
        document.model_dump_json(),
        base_analysis_id="base",
        commands=[EditCommand("deleteElements", {"elementIds": element_ids})],
    )

    assert len(refs) == 3_000
    assert not list(result.document.iterate_items())


def test_merge_of_hundreds_of_texts_across_parents_keeps_reading_order():
    document = DoclingDocument(name="mass-merge")
    texts = []
    for index in range(100):
        texts.append(document.add_text(label=DocItemLabel.TEXT, text=f"a{index}"))
        section = document.add_heading(text=f"[section {index}]", level=1)
        texts.append(document.add_text(label=DocItemLabel.TEXT, text=f"b{index}", parent=section))
    element_ids = [f"base:{text.self_ref}" for text in reversed(texts)]

    result = DoclingDocumentEditor().apply(
        document.model_dump_json(),
        base_analysis_id="base",
        commands=[EditCommand("mergeText", {"elementIds": element_ids, "separator": " "})],
    )

    merged = result.document.texts[0]
    assert merged.text == " ".join(text.text for text in texts)
    assert [item.text for item, _ in result.document.iterate_items()][:2] == [
        merged.text,
        "[section 0]",
    ]


def test_realistic_structure_reorders_without_moving_provenance():
    raw = _realistic_document()
    document = DoclingDocument.model_validate_json(raw)
    section = next(
        item for item, _ in document.iterate_items() if item.label == DocItemLabel.SECTION_HEADER
    )
    children = list(section.children)
    original = children[0].resolve(document)
    result = DoclingDocumentEditor().apply(
        raw,
        base_analysis_id="base",
        commands=[
            EditCommand(
                "moveElement",
                {
                    "elementId": f"base:{children[0].cref}",
                    "targetElementId": f"base:{children[-1].cref}",
                    "placement": "before",
                },
            )
        ],
    )
    moved = next(
        item for item, _ in result.document.iterate_items() if item.self_ref == children[0].cref
    )
    assert moved.prov[0].bbox == original.prov[0].bbox
    assert result.document.validate_tree(result.document.body)


def test_move_moves_subtree_to_the_drop_target_parent():
    document = DoclingDocument(name="cross-parent-move")
    first = document.add_text(label=DocItemLabel.TEXT, text="[first]")
    section = document.add_heading(text="[section]", level=1)
    nested = document.add_text(label=DocItemLabel.TEXT, text="[nested]", parent=section)
    result = DoclingDocumentEditor().apply(
        document.model_dump_json(),
        base_analysis_id="base",
        commands=[
            EditCommand(
                "moveElement",
                {
                    "elementId": f"base:{first.self_ref}",
                    "targetElementId": f"base:{nested.self_ref}",
                    "placement": "before",
                },
            )
        ],
    )
    moved_section = next(
        item for item, _ in result.document.iterate_items() if item.self_ref == section.self_ref
    )
    assert [child.resolve(result.document).text for child in moved_section.children] == [
        "[first]",
        "[nested]",
    ]
    result.document.validate_tree(result.document.body, raise_on_error=True)


def test_move_supports_explicit_after_and_inside_destinations():
    document = DoclingDocument(name="explicit-move")
    first = document.add_text(label=DocItemLabel.TEXT, text="[first]")
    second = document.add_text(label=DocItemLabel.TEXT, text="[second]")
    section = document.add_heading(text="[section]", level=1)
    result = DoclingDocumentEditor().apply(
        document.model_dump_json(),
        base_analysis_id="base",
        commands=[
            EditCommand(
                "moveElement",
                {
                    "elementId": f"base:{first.self_ref}",
                    "targetElementId": f"base:{second.self_ref}",
                    "placement": "after",
                },
            ),
            EditCommand(
                "moveElement",
                {
                    "elementId": f"base:{second.self_ref}",
                    "targetElementId": f"base:{section.self_ref}",
                    "placement": "inside",
                },
            ),
        ],
    )
    moved_section = next(
        item for item, _ in result.document.iterate_items() if item.self_ref == section.self_ref
    )
    assert [child.resolve(result.document).text for child in moved_section.children] == ["[second]"]
    assert result.document.export_to_markdown().startswith("[first]\n\n## [section]\n\n[second]")
    result.document.validate_tree(result.document.body, raise_on_error=True)


def test_move_subtree_rejects_an_incompatible_docling_private_api():
    class IncompatibleDocument:
        def _move_subtree(self, unexpected):
            return unexpected

    with pytest.raises(AnalysisEditError, match="incompatible subtree move API"):
        DoclingDocumentEditor._move_subtree(IncompatibleDocument(), object(), object(), 0)


def test_projector_normalizes_bottom_left_bboxes_for_the_frontend():
    document = DoclingDocument(name="bbox")
    document.pages[1] = PageItem(page_no=1, size=Size(width=100, height=200))
    document.add_text(
        label=DocItemLabel.TEXT,
        text="located",
        prov=ProvenanceItem(
            page_no=1,
            bbox=BoundingBox(
                l=10,
                t=180,
                r=40,
                b=160,
                coord_origin=CoordOrigin.BOTTOMLEFT,
            ),
            charspan=(0, 7),
        ),
    )
    raw = document.model_dump_json()
    mutation = DoclingDocumentEditor().apply(raw, base_analysis_id="bbox", commands=[])
    projected = DoclingAnalysisProjector().project(
        mutation.document,
        base_analysis_id="bbox",
        logical_ids=mutation.logical_ids,
    )
    page = json.loads(projected.pages_json)[0]
    assert page["elements"][0]["bbox"] == [10.0, 20.0, 40.0, 40.0]


def test_projector_pages_use_the_parser_element_types():
    """#396: the workspace shows the projection by default, so its page elements
    must carry the same types as a fresh conversion (a list item is "list")."""
    document = DoclingDocument(name="types")
    document.pages[1] = PageItem(page_no=1, size=Size(width=100, height=200))
    prov = ProvenanceItem(
        page_no=1,
        bbox=BoundingBox(l=10, t=20, r=40, b=40, coord_origin=CoordOrigin.TOPLEFT),
        charspan=(0, 4),
    )
    group = document.add_group(label=GroupLabel.LIST, name="items")
    document.add_list_item(text="item", parent=group, prov=prov)
    document.add_text(label=DocItemLabel.TEXT, text="body", prov=prov)
    projected = DoclingAnalysisEngine().project(
        document.model_dump_json(), base_analysis_id="types", commands=[]
    )
    expected, _ = extract_pages_detail(document)

    page = json.loads(projected.pages_json)[0]

    assert [element["type"] for element in page["elements"]] == ["list", "text"]
    assert page["elements"] == [asdict(element) for element in expected[0].elements]


def test_projector_renders_edited_text_without_overwriting_original_ocr_text():
    document = DoclingDocument(name="edited-export")
    item = document.add_text(label=DocItemLabel.TEXT, text="Original OCR text")
    item.text = "Edited user text"
    projected = DoclingAnalysisProjector().project(
        document,
        base_analysis_id="base",
        logical_ids={
            f"base:{document.body.self_ref}": document.body.self_ref,
            f"base:{item.self_ref}": item.self_ref,
        },
    )

    assert "Edited user text" in projected.content_markdown
    assert "Edited user text" in projected.content_html
    serialized = DoclingDocument.model_validate_json(projected.document_json)
    serialized_item = next(
        candidate for candidate in serialized.texts if candidate.self_ref == item.self_ref
    )
    assert serialized_item.text == "Edited user text"
    assert serialized_item.orig == "Original OCR text"


@pytest.mark.parametrize(
    "command_type,payload",
    [
        ("replaceText", {"elementId": "first", "text": "Edited"}),
        ("setHeadingLevel", {"elementId": "heading", "level": 2}),
        ("mergeText", {"elementIds": ["first", "second"], "separator": " "}),
        (
            "moveElement",
            {"elementId": "first", "targetElementId": "nested", "placement": "before"},
        ),
        ("deleteElement", {"elementId": "second"}),
        ("deleteElements", {"elementIds": ["first", "second"]}),
    ],
)
def test_projection_round_trips_every_supported_command(command_type, payload):
    document = DoclingDocument(name="projection-round-trip")
    first = document.add_text(label=DocItemLabel.TEXT, text="First")
    second = document.add_text(label=DocItemLabel.TEXT, text="Second")
    heading = document.add_heading(text="Heading", level=1)
    nested = document.add_text(label=DocItemLabel.TEXT, text="Nested", parent=heading)
    logical_ids = {
        "first": f"base:{first.self_ref}",
        "second": f"base:{second.self_ref}",
        "heading": f"base:{heading.self_ref}",
        "nested": f"base:{nested.self_ref}",
    }
    resolved_payload = {
        key: [logical_ids[value] for value in values]
        if isinstance(values, list)
        else logical_ids.get(values, values)
        for key, values in payload.items()
    }
    mutation = DoclingDocumentEditor().apply(
        document.model_dump_json(),
        base_analysis_id="base",
        commands=[EditCommand(command_type, resolved_payload)],
    )
    projector = DoclingAnalysisProjector()
    projected = projector.project(
        mutation.document,
        base_analysis_id="base",
        logical_ids=mutation.logical_ids,
    )
    reprojected = projector.project_serialized(
        projected.document_json,
        base_analysis_id="base",
        editor_model_json=projected.editor_model_json,
    )

    assert reprojected.document_json == projected.document_json
    assert reprojected.content_markdown == projected.content_markdown
    assert reprojected.content_html == projected.content_html
    assert reprojected.pages_json == projected.pages_json
    assert reprojected.editor_model_json == projected.editor_model_json
    assert reprojected.tree == projected.tree


def test_realistic_projection_round_trip_preserves_nested_structure_and_provenance():
    raw = _realistic_document()
    document = DoclingDocument.model_validate_json(raw)
    paragraph = next(
        item
        for item, _ in document.iterate_items()
        if item.label == DocItemLabel.TEXT and item.text == "[paragraph]"
    )
    mutation = DoclingDocumentEditor().apply(
        raw,
        base_analysis_id="base",
        commands=[
            EditCommand(
                "replaceText",
                {"elementId": f"base:{paragraph.self_ref}", "text": "[edited paragraph]"},
            )
        ],
    )
    projector = DoclingAnalysisProjector()
    projected = projector.project(
        mutation.document,
        base_analysis_id="base",
        logical_ids=mutation.logical_ids,
    )
    reprojected = projector.project_serialized(
        projected.document_json,
        base_analysis_id="base",
        editor_model_json=projected.editor_model_json,
    )

    assert [page["page_number"] for page in json.loads(projected.pages_json)] == [1, 2]
    assert "[edited paragraph]" in projected.content_markdown
    assert any(node.children for node in projected.tree)
    assert reprojected.pages_json == projected.pages_json
    assert reprojected.editor_model_json == projected.editor_model_json
    assert reprojected.tree == projected.tree


@pytest.fixture
async def edit_service(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "editor.db"))
    await database.init_db()
    documents = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    analysis_state = SqliteDocumentAnalysisRepository()
    edits = SqliteAnalysisEditRepository()
    document = Document(id="doc-1", filename="fixture.pdf", storage_path="/tmp/fixture.pdf")
    await documents.insert(document, scope=_SCOPE)
    raw, _, _ = _document()
    job = AnalysisJob(
        id="analysis-1",
        document_id=document.id,
        status=AnalysisStatus.COMPLETED,
        content_markdown="First",
        content_html="<p>First</p>",
        pages_json="[]",
        document_json=raw,
    )
    await analyses.insert(job, scope=_SCOPE)
    await analyses.update_status(job, scope=_SCOPE)
    await set_selection(document.id, job.id)
    service = AnalysisEditService(
        analysis_repo=analyses,
        document_repo=documents,
        analysis_state_repo=analysis_state,
        current_analysis=CurrentAnalysisResolver(state_repo=analysis_state, analysis_repo=analyses),
        edit_repo=edits,
        engine=DoclingAnalysisEngine(),
    )
    return service, edits, analyses


@pytest.mark.asyncio
async def test_save_persists_commands_and_rebuilds_edited_cache(edit_service):
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    saved = await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Edited"})],
        expected_sequence=0,
        scope=_SCOPE,
    )
    assert saved.applied_through_sequence == 1
    assert "Edited" in saved.job.content_markdown
    stream = await edits.find_stream("analysis-1", scope=_SCOPE)
    assert stream is not None
    commands = await edits.list_commands(stream.analysis_id, scope=_SCOPE)
    assert len(commands) == 1
    assert commands[0].command.payload["text"] == "Edited"
    rebuilt = await _load_replayed(service)
    assert rebuilt.job.document_json == saved.job.document_json


@pytest.mark.asyncio
async def test_edit_stream_and_cache_belong_to_one_analysis(edit_service):
    service, edits, analyses = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Edited"})],
        expected_sequence=0,
        scope=_SCOPE,
    )

    stream = await edits.find_stream("analysis-1", scope=_SCOPE)
    cache = await edits.find_cache("analysis-1", scope=_SCOPE)
    assert stream is not None and stream.analysis_id == "analysis-1"
    assert cache is not None and cache.analysis_id == "analysis-1"
    assert len(await edits.list_commands("analysis-1", scope=_SCOPE)) == 1

    async with database.get_connection() as connection:
        with pytest.raises(sqlite3.IntegrityError):
            await connection.execute(
                """INSERT INTO analysis_edit_streams
                   (analysis_id, base_document_hash, engine_version, created_at)
                   VALUES ('missing-analysis', 'hash', 'v1', '2026-11-11')"""
            )

    await analyses.delete("analysis-1", scope=_SCOPE)
    assert await edits.find_stream("analysis-1", scope=_SCOPE) is None
    assert await edits.find_cache("analysis-1", scope=_SCOPE) is None
    assert await edits.list_commands("analysis-1", scope=_SCOPE) == []


def _service_with_chunks(chunk_count: int, engine=None) -> AnalysisEditService:
    """A service on the fixture database whose document has `chunk_count` live chunks."""
    return AnalysisEditService(
        analysis_repo=SqliteAnalysisRepository(),
        document_repo=SqliteDocumentRepository(),
        analysis_state_repo=SqliteDocumentAnalysisRepository(),
        current_analysis=_current_analysis(),
        edit_repo=SqliteAnalysisEditRepository(),
        engine=engine or DoclingAnalysisEngine(),
        chunk_repo=Mock(count_for_document=AsyncMock(return_value=chunk_count)),
    )


class _ThreadRecordingEngine:
    """Delegate to the real engine and record the thread each call runs in."""

    def __init__(self) -> None:
        self.engine = DoclingAnalysisEngine()
        self.threads: list[int] = []

    def project(self, *args, **kwargs):
        self.threads.append(threading.get_ident())
        return self.engine.project(*args, **kwargs)

    def project_serialized(self, *args, **kwargs):
        self.threads.append(threading.get_ident())
        return self.engine.project_serialized(*args, **kwargs)


@pytest.mark.asyncio
async def test_engine_never_runs_on_the_event_loop_thread(edit_service):
    """#394: replay and projection are CPU-bound, so they run in a worker thread."""
    engine = _ThreadRecordingEngine()
    service = _service_with_chunks(0, engine=engine)
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    command = EditCommand("replaceText", {"elementId": text_id, "text": "Edited"})

    await service.preview("doc-1", [command], scope=_SCOPE)
    await service.save("doc-1", [command], 0, scope=_SCOPE)
    await service.load_editor("doc-1", scope=_SCOPE)

    assert len(engine.threads) >= 4
    assert threading.get_ident() not in engine.threads


@pytest.mark.asyncio
async def test_working_result_id_names_its_base_analysis(edit_service):
    """#395: two analyses of one document no longer share a working id."""
    service, _, _ = edit_service

    snapshot = await service.load_editor("doc-1", scope=_SCOPE)

    assert snapshot.job.id == "working:doc-1:analysis-1"


@pytest.mark.asyncio
async def test_corrupt_edited_cache_is_replayed_instead_of_failing(edit_service):
    """#395: the cache is rebuildable, so an unreadable one falls back to the stream."""
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Edited"})],
        0,
        scope=_SCOPE,
    )
    assert await edits.find_cache("analysis-1", scope=_SCOPE) is not None
    async with database.get_connection() as connection:
        await connection.execute(
            "UPDATE edited_analysis_cache SET document_json = ? WHERE analysis_id = ?",
            ("{not json", "analysis-1"),
        )
        await connection.commit()

    reloaded = await _service_with_chunks(0).load_editor("doc-1", scope=_SCOPE)

    assert "Edited" in reloaded.job.content_markdown


@pytest.mark.asyncio
async def test_chunks_with_no_recorded_source_are_stale(edit_service):
    """#393: chunks made before 0.7.4 have no source row, so their provenance is unknown."""
    assert (await _service_with_chunks(3).load_editor("doc-1", scope=_SCOPE)).chunks_stale
    assert not (await _service_with_chunks(0).load_editor("doc-1", scope=_SCOPE)).chunks_stale

    service = _service_with_chunks(3)
    current_hash = hashlib.sha256(
        (await service.load_editor("doc-1", scope=_SCOPE)).job.document_json.encode("utf-8")
    ).hexdigest()
    await set_chunk_source("doc-1", "analysis-1", current_hash)
    assert not (await service.load_editor("doc-1", scope=_SCOPE)).chunks_stale


@pytest.mark.asyncio
async def test_staleness_hashes_the_result_only_against_a_recorded_source(
    edit_service, monkeypatch
):
    """Without a recorded chunk source there is no hash to compare: none is computed."""
    hashed = []

    def spy(document_json):
        hashed.append(document_json)
        return "0" * 64

    monkeypatch.setattr("services.analysis_edit_service.hash_result", spy)
    service = _service_with_chunks(3)

    assert await service._has_stale_chunks("doc-1", "analysis-1", "{}", scope=_SCOPE)
    assert hashed == []

    await set_chunk_source("doc-1", "analysis-1", "0" * 64)
    assert not await service._has_stale_chunks("doc-1", "analysis-1", "{}", scope=_SCOPE)
    assert hashed == ["{}"]


@pytest.mark.asyncio
async def test_empty_save_returns_the_requested_analysis(edit_service):
    """#393: an empty save answers for the analysis the client edits, not the current one."""
    service, _, analyses = edit_service
    other_doc = DoclingDocument(name="other")
    other_doc.add_text(label=DocItemLabel.TEXT, text="Other analysis")
    other = AnalysisJob(
        id="analysis-2",
        document_id="doc-1",
        status=AnalysisStatus.COMPLETED,
        content_markdown="Other analysis",
        content_html="<p>Other analysis</p>",
        pages_json="[]",
        document_json=other_doc.model_dump_json(),
    )
    await analyses.insert(other, scope=_SCOPE)
    await analyses.update_status(other, scope=_SCOPE)
    await set_selection("doc-1", "analysis-1")

    snapshot = await service.save("doc-1", [], 0, "analysis-2", scope=_SCOPE)

    assert snapshot.base_analysis_id == "analysis-2"
    assert "Other analysis" in snapshot.job.content_markdown


@pytest.mark.asyncio
async def test_current_result_always_uses_saved_edits_for_selected_analysis(edit_service):
    service, _, _ = edit_service
    states = SqliteDocumentAnalysisRepository()
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Edited"})],
        0,
        scope=_SCOPE,
    )
    assert (await states.find_state("doc-1", scope=_SCOPE)).current_analysis_id == "analysis-1"
    assert (
        "Edited" in (await service.load_current_edited("doc-1", scope=_SCOPE)).job.content_markdown
    )

    await set_selection("doc-1", "analysis-1")
    assert (
        "Edited" in (await service.load_current_edited("doc-1", scope=_SCOPE)).job.content_markdown
    )
    assert "Edited" in (await service.load_editor("doc-1", scope=_SCOPE)).job.content_markdown

    await set_chunk_source("doc-1", "analysis-1", "0" * 64)
    assert (await service.load_current_edited("doc-1", scope=_SCOPE)).chunks_stale
    edited_hash = hashlib.sha256(
        (await service.load_current_edited("doc-1", scope=_SCOPE)).job.document_json.encode("utf-8")
    ).hexdigest()
    await set_chunk_source("doc-1", "analysis-1", edited_hash)
    assert not (await service.load_editor("doc-1", scope=_SCOPE)).chunks_stale

    await service.set_command_active("doc-1", CommandActivation(1, False), 1, scope=_SCOPE)
    assert (await service.load_current_edited("doc-1", scope=_SCOPE)).chunks_stale
    await service.set_command_active("doc-1", CommandActivation(1, True), 2, scope=_SCOPE)
    assert not (await service.load_current_edited("doc-1", scope=_SCOPE)).chunks_stale

    await set_selection("doc-1", None)
    with pytest.raises(AnalysisEditUnavailableError, match="no active analysis"):
        await service.load_current_edited("doc-1", scope=_SCOPE)


@pytest.mark.asyncio
async def test_saved_edits_can_be_reverted_reapplied_and_rebuilt(edit_service):
    service, edits, analyses = edit_service
    exports = ExportService(
        SqliteDocumentRepository(),
        analyses,
        current_result_service=service,
        file_store=Mock(),
    )
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    ids = {element.text: element.id for element in initial.projection.elements if element.text}
    saved = await service.save(
        "doc-1",
        [
            EditCommand("replaceText", {"elementId": ids["First"], "text": "First edited"}),
            EditCommand("replaceText", {"elementId": ids["Second"], "text": "Second edited"}),
        ],
        expected_sequence=0,
        scope=_SCOPE,
    )
    assert "First edited" in saved.job.content_markdown

    reverted = await service.set_command_active(
        "doc-1", CommandActivation(1, False), expected_sequence=2, scope=_SCOPE
    )
    assert reverted.applied_through_sequence == 3
    assert "First edited" not in reverted.job.content_markdown
    assert "Second edited" in reverted.job.content_markdown
    assert (
        await service.load_current_edited("doc-1", scope=_SCOPE)
    ).job.content_markdown == reverted.job.content_markdown
    assert (
        await exports.export("doc-1", ExportFormat.MD, scope=_SCOPE)
    ).content == reverted.job.content_markdown
    assert (
        await exports.export("doc-1", ExportFormat.JSON, scope=_SCOPE)
    ).content == reverted.job.document_json
    assert (
        await exports.export_edited("doc-1", ExportFormat.MD, "analysis-1", scope=_SCOPE)
    ).content == reverted.job.content_markdown
    assert (
        await exports.export("doc-1", ExportFormat.MD, "analysis-1", scope=_SCOPE)
    ).content != reverted.job.content_markdown

    stream = await edits.find_stream("analysis-1", scope=_SCOPE)
    assert stream is not None
    records = await edits.list_commands(stream.analysis_id, scope=_SCOPE)
    commands, states = resolve_active_edit_commands(records)
    assert [command.payload["text"] for command in commands] == ["Second edited"]
    assert states == {1: False, 2: True}
    assert records[2].command.command_type == "setCommandActive"
    assert records[2].command.payload == {"targetSequence": 1, "active": False}
    assert (await _load_replayed(service)).job.document_json == reverted.job.document_json

    reapplied = await service.set_command_active(
        "doc-1", CommandActivation(1, True), expected_sequence=3, scope=_SCOPE
    )
    assert reapplied.applied_through_sequence == 4
    assert "First edited" in reapplied.job.content_markdown
    assert "Second edited" in reapplied.job.content_markdown
    assert (
        await exports.export("doc-1", ExportFormat.MD, scope=_SCOPE)
    ).content == reapplied.job.content_markdown
    assert (
        await exports.export_edited("doc-1", ExportFormat.JSON, "analysis-1", scope=_SCOPE)
    ).content == reapplied.job.document_json
    assert (await _load_replayed(service)).job.document_json == reapplied.job.document_json
    assert len(await edits.list_commands(stream.analysis_id, scope=_SCOPE)) == 4


@pytest.mark.asyncio
async def test_saved_history_action_rejects_stale_and_invalid_targets(edit_service):
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Edited"})],
        0,
        scope=_SCOPE,
    )
    with pytest.raises(AnalysisEditConflictError):
        await service.set_command_active(
            "doc-1", CommandActivation(1, False), expected_sequence=0, scope=_SCOPE
        )
    with pytest.raises(AnalysisEditError, match="does not exist"):
        await service.set_command_active(
            "doc-1", CommandActivation(99, False), expected_sequence=1, scope=_SCOPE
        )

    stream = await edits.find_stream("analysis-1", scope=_SCOPE)
    assert stream is not None
    assert len(await edits.list_commands(stream.analysis_id, scope=_SCOPE)) == 1
    assert "Edited" in (await service.load_editor("doc-1", scope=_SCOPE)).job.content_markdown


@pytest.mark.asyncio
async def test_reverting_an_edit_needed_by_a_later_edit_keeps_history_unchanged(edit_service):
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    ids = {element.text: element.id for element in initial.projection.elements if element.text}
    saved = await service.save(
        "doc-1",
        [
            EditCommand("setHeadingLevel", {"elementId": ids["Heading"], "level": -1}),
            EditCommand(
                "mergeText",
                {"elementIds": [ids["Heading"], ids["First"]], "separator": " "},
            ),
        ],
        expected_sequence=0,
        scope=_SCOPE,
    )

    with pytest.raises(AnalysisEditError, match="Cannot revert edit #1"):
        await service.set_command_active(
            "doc-1", CommandActivation(1, False), expected_sequence=2, scope=_SCOPE
        )

    stream = await edits.find_stream("analysis-1", scope=_SCOPE)
    assert stream is not None
    assert len(await edits.list_commands(stream.analysis_id, scope=_SCOPE)) == 2
    assert (
        await service.load_editor("doc-1", scope=_SCOPE)
    ).job.document_json == saved.job.document_json


@pytest.mark.asyncio
async def test_repeated_unedited_load_reuses_projection_until_save(edit_service):
    service, _edits, _analyses = edit_service
    original = service._replay
    service._replay = Mock(wraps=original)

    initial = await service.load_editor("doc-1", scope=_SCOPE)
    again = await service.load_editor("doc-1", scope=_SCOPE)
    assert initial.projection is again.projection
    service._replay.assert_called_once()

    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Updated"})],
        0,
        scope=_SCOPE,
    )
    saved = await service.load_editor("doc-1", scope=_SCOPE)
    assert "Updated" in saved.job.content_markdown


@pytest.mark.parametrize(
    "command_type,payload",
    [
        ("replaceText", {"element": "First", "text": "Edited"}),
        ("setHeadingLevel", {"element": "Heading", "level": 2}),
        ("mergeText", {"elements": ["First", "Second"], "separator": " "}),
        ("moveElement", {"element": "First", "target": "Second", "placement": "after"}),
        ("deleteElement", {"element": "Second"}),
        ("deleteElements", {"elements": ["First", "Second"]}),
    ],
)
@pytest.mark.asyncio
async def test_every_durable_command_saves_and_replays(edit_service, command_type, payload):
    service, _edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    ids = {element.text: element.id for element in initial.projection.elements if element.text}
    if command_type == "mergeText":
        command_payload = {
            "elementIds": [ids[text] for text in payload["elements"]],
            "separator": payload["separator"],
        }
    elif command_type == "deleteElements":
        command_payload = {"elementIds": [ids[text] for text in payload["elements"]]}
    elif command_type == "moveElement":
        command_payload = {
            "elementId": ids[payload["element"]],
            "targetElementId": ids[payload["target"]],
            "placement": payload["placement"],
        }
    else:
        command_payload = {"elementId": ids[payload["element"]]} | {
            key: value for key, value in payload.items() if key != "element"
        }

    saved = await service.save(
        "doc-1", [EditCommand(command_type, command_payload)], expected_sequence=0, scope=_SCOPE
    )
    rebuilt = await _load_replayed(service)

    assert saved.applied_through_sequence == rebuilt.applied_through_sequence == 1
    assert _projection_values(saved) == _projection_values(rebuilt)


async def _load_replayed(service, document_id="doc-1", analysis_id="analysis-1"):
    """The editor state replayed from the command stream, without the working copy."""
    async with database.get_connection() as connection:
        await connection.execute(
            "DELETE FROM edited_analysis_cache WHERE analysis_id = ?", (analysis_id,)
        )
        await connection.commit()
    return await service.load_editor(document_id, scope=_SCOPE)


def _projection_values(snapshot):
    return (
        snapshot.job.document_json,
        snapshot.job.content_markdown,
        snapshot.job.content_html,
        snapshot.job.pages_json,
        snapshot.projection.editor_model_json,
        snapshot.projection.tree,
    )


@pytest.mark.asyncio
async def test_preview_and_save_project_the_same_document(edit_service):
    service, _edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    commands = [EditCommand("replaceText", {"elementId": text_id, "text": "Edited"})]

    preview = await service.preview("doc-1", commands, scope=_SCOPE)
    saved = await service.save("doc-1", commands, expected_sequence=0, scope=_SCOPE)

    assert preview.applied_through_sequence == saved.applied_through_sequence == 1
    assert _projection_values(preview) == _projection_values(saved)


@pytest.mark.asyncio
async def test_load_replays_saved_stream_when_edited_cache_is_missing(edit_service):
    service, _edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    saved = await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Replayed"})],
        expected_sequence=0,
        scope=_SCOPE,
    )

    async with database.get_connection() as connection:
        await connection.execute(
            "DELETE FROM edited_analysis_cache WHERE analysis_id = ?",
            ("analysis-1",),
        )
        await connection.commit()

    reloaded = await service.load_editor("doc-1", scope=_SCOPE)
    assert reloaded.applied_through_sequence == saved.applied_through_sequence
    assert _projection_values(reloaded) == _projection_values(saved)


@pytest.mark.asyncio
async def test_load_replays_a_stream_saved_by_another_engine_version(edit_service, monkeypatch):
    """A working copy projected by another engine version is not trusted."""
    service, _edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    saved = await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Replayed"})],
        expected_sequence=0,
        scope=_SCOPE,
    )
    async with database.get_connection() as connection:
        await connection.execute(
            "UPDATE analysis_edit_streams SET engine_version = ? WHERE analysis_id = ?",
            ("analysis-editor-0", "analysis-1"),
        )
        await connection.commit()
    read_working_copy = AsyncMock()
    monkeypatch.setattr(service, "_project_cache", read_working_copy)

    reloaded = await service.load_editor("doc-1", scope=_SCOPE)

    read_working_copy.assert_not_awaited()
    assert _projection_values(reloaded) == _projection_values(saved)


@pytest.mark.asyncio
async def test_a_save_stamps_the_stream_with_the_current_engine_version(edit_service):
    """After a save by this engine, the working copy is trusted again."""
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "First"})],
        0,
        scope=_SCOPE,
    )
    async with database.get_connection() as connection:
        await connection.execute(
            "UPDATE analysis_edit_streams SET engine_version = ? WHERE analysis_id = ?",
            ("analysis-editor-0", "analysis-1"),
        )
        await connection.commit()

    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Second"})],
        1,
        scope=_SCOPE,
    )

    assert (await edits.find_stream("analysis-1", scope=_SCOPE)).engine_version == ENGINE_VERSION


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("document_json", '{"not": "a docling document"}'),
        ("document_json", "not json"),
        ("editor_model_json", "not json"),
        ("editor_model_json", '{"elements": [{"id": "x"}]}'),
    ],
)
@pytest.mark.asyncio
async def test_load_replays_saved_stream_when_edited_cache_is_corrupt(
    edit_service, caplog, column, value
):
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    saved = await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Replayed"})],
        expected_sequence=0,
        scope=_SCOPE,
    )

    async with database.get_connection() as connection:
        await connection.execute(
            f"UPDATE edited_analysis_cache SET {column} = ? WHERE analysis_id = ?",
            (value, "analysis-1"),
        )
        await connection.commit()
    assert await edits.find_cache("analysis-1", scope=_SCOPE) is not None  # the row is still there

    with caplog.at_level(logging.WARNING):
        reloaded = await service.load_editor("doc-1", scope=_SCOPE)

    assert reloaded.applied_through_sequence == saved.applied_through_sequence
    assert _projection_values(reloaded) == _projection_values(saved)
    record = next(r for r in caplog.records if "edited cache" in r.getMessage())
    assert record.editor_operation == "load"
    assert record.document_id == "doc-1"
    assert record.base_analysis_id == "analysis-1"


@pytest.mark.asyncio
async def test_preview_failure_logs_safe_editor_context(edit_service, caplog):
    service, _edits, _ = edit_service
    caplog.set_level(logging.ERROR, logger="services.analysis_edit_service")

    with pytest.raises(AnalysisEditError):
        await service.preview(
            "doc-1",
            [EditCommand("replaceText", {"elementId": "missing", "text": "private editor text"})],
            scope=_SCOPE,
        )

    record = caplog.records[-1]
    assert record.editor_operation == "preview"
    assert record.document_id == "doc-1"
    assert record.base_analysis_id == "analysis-1"
    assert record.command_count == 1
    assert record.command_types == ["replaceText"]
    assert "private editor text" not in caplog.text


@pytest.mark.asyncio
async def test_save_sequence_conflict_does_not_append(edit_service):
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "One"})],
        expected_sequence=0,
        scope=_SCOPE,
    )
    with pytest.raises(AnalysisEditConflictError):
        await service.save(
            "doc-1",
            [EditCommand("replaceText", {"elementId": text_id, "text": "Two"})],
            expected_sequence=0,
            scope=_SCOPE,
        )
    stream = await edits.find_stream("analysis-1", scope=_SCOPE)
    assert stream is not None
    # A second first-save request may have observed no stream before this save.
    await edits.create_stream(stream, scope=_SCOPE)
    assert len(await edits.list_commands(stream.analysis_id, scope=_SCOPE)) == 1


@pytest.mark.asyncio
async def test_each_base_analysis_has_an_independent_edited_cache(edit_service):
    service, _edits, analyses = edit_service
    service._graph_writer = AsyncMock()
    raw, _, _ = _document()
    second = AnalysisJob(
        id="analysis-2",
        document_id="doc-1",
        status=AnalysisStatus.COMPLETED,
        content_markdown="Second base",
        content_html="<p>Second base</p>",
        pages_json="[]",
        document_json=raw,
    )
    await analyses.insert(second, scope=_SCOPE)
    await analyses.update_status(second, scope=_SCOPE)
    second_loaded = await service.load_editor("doc-1", "analysis-2", scope=_SCOPE)
    text_id = next(
        element.id for element in second_loaded.projection.elements if element.type == "text"
    )
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Second edit"})],
        expected_sequence=0,
        analysis_id="analysis-2",
        scope=_SCOPE,
    )
    first = await service.load_editor("doc-1", "analysis-1", scope=_SCOPE)
    second_after = await service.load_editor("doc-1", "analysis-2", scope=_SCOPE)
    assert "Second edit" not in first.job.content_markdown
    assert "Second edit" in second_after.job.content_markdown
    assert first.job.id != second_after.job.id
    assert (first.job.id, second_after.job.id) == (
        "working:doc-1:analysis-1",
        "working:doc-1:analysis-2",
    )
    service._graph_writer.write_document_tree.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_document_or_analysis_is_not_found(edit_service):
    service, _, analyses = edit_service
    await analyses.insert(AnalysisJob(id="analysis-pending", document_id="doc-1"), scope=_SCOPE)
    await SqliteDocumentRepository().insert(
        Document(id="doc-2", filename="other.pdf", storage_path="/tmp/other.pdf"),
        scope=_SCOPE,
    )
    other = AnalysisJob(
        id="analysis-other",
        document_id="doc-2",
        status=AnalysisStatus.COMPLETED,
        document_json=_document()[0],
    )
    await analyses.insert(other, scope=_SCOPE)
    await analyses.update_status(other, scope=_SCOPE)

    with pytest.raises(AnalysisEditNotFoundError, match="Document not found: missing-doc"):
        await service.load_editor("missing-doc", scope=_SCOPE)
    with pytest.raises(AnalysisEditNotFoundError, match="Analysis not found: missing-analysis"):
        await service.load_editor("doc-1", "missing-analysis", scope=_SCOPE)
    # A completed analysis of another document must not be editable through this one.
    with pytest.raises(AnalysisEditNotFoundError, match="Analysis not found: analysis-other"):
        await service.load_editor("doc-1", "analysis-other", scope=_SCOPE)
    # An analysis that exists but is not completed is unusable, not missing.
    with pytest.raises(AnalysisEditUnavailableError) as unusable:
        await service.load_editor("doc-1", "analysis-pending", scope=_SCOPE)
    assert not isinstance(unusable.value, AnalysisEditNotFoundError)


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (AnalysisEditNotFoundError("missing"), 404),
        (AnalysisEditUnavailableError("unusable"), 409),
        (AnalysisEditConflictError("stale"), 409),
        (AnalysisEditError("invalid"), 400),
    ],
)
def test_api_maps_edit_errors_to_http_status(error, status):
    assert to_http_error(error).status_code == status


def test_projection_reads_its_editor_model():
    projection = ProjectedAnalysis(
        document_json="{}",
        content_markdown="",
        content_html="",
        pages_json="[]",
        editor_model_json='{"elements": [{"id": "e1"}]}',
        tree=(),
        elements=(),
    )

    assert projection.read_editor_model() == {"elements": [{"id": "e1"}]}


# --- Fast save and load: the working copy (edited cache) -------------------------


SHIFT = "analysis-shift"


def _table(texts: list[list[str]], *, header_row: bool = False) -> TableData:
    cells = [
        TableCell(
            text=text,
            start_row_offset_idx=row,
            end_row_offset_idx=row + 1,
            start_col_offset_idx=col,
            end_col_offset_idx=col + 1,
            column_header=header_row and row == 0,
        )
        for row, line in enumerate(texts)
        for col, text in enumerate(line)
    ]
    return TableData(num_rows=len(texts), num_cols=len(texts[0]), table_cells=cells)


def _shifting_document() -> str:
    """Texts, a section and two tables: a delete renumbers the items after it."""
    doc = DoclingDocument(name="shifting")
    for text in ("Zero", "One", "Two", "Three", "Four", "Five"):
        doc.add_text(label=DocItemLabel.TEXT, text=text)
    section = doc.add_heading(text="Section", level=1)
    doc.add_table(data=_table([["a", "b"], ["c", "d"]]), parent=section)
    doc.add_table(data=_table([["e", "f"], ["g", "h"]]), parent=section)
    doc.add_text(label=DocItemLabel.TEXT, text="Six", parent=section)
    return doc.model_dump_json()


async def _insert_analysis(analyses, analysis_id: str, raw: str) -> None:
    job = AnalysisJob(
        id=analysis_id,
        document_id="doc-1",
        status=AnalysisStatus.COMPLETED,
        content_markdown="",
        content_html="",
        pages_json="[]",
        document_json=raw,
    )
    await analyses.insert(job, scope=_SCOPE)
    await analyses.update_status(job, scope=_SCOPE)


class _CountingEngine:
    """Delegate to the real engine and count the full replays and the
    commands applied on a working copy."""

    def __init__(self) -> None:
        self.engine = DoclingAnalysisEngine()
        self.replays = 0
        self.incremental: list[list[EditCommand]] = []

    def project(self, *args, **kwargs):
        self.replays += 1
        return self.engine.project(*args, **kwargs)

    def project_serialized(self, *args, **kwargs):
        return self.engine.project_serialized(*args, **kwargs)

    def apply_on_cached(self, *args, **kwargs):
        self.incremental.append(list(kwargs["commands"]))
        return self.engine.apply_on_cached(*args, **kwargs)


async def _replayed_projection(edits, analysis_id: str, raw: str) -> ProjectedAnalysis:
    """The stream of `analysis_id` replayed from its base, as the reference."""
    commands, _ = resolve_active_edit_commands(await edits.list_commands(analysis_id, scope=_SCOPE))
    return DoclingAnalysisEngine().project(raw, base_analysis_id=analysis_id, commands=commands)


def _projected_values(projection: ProjectedAnalysis):
    return (
        projection.document_json,
        projection.content_markdown,
        projection.content_html,
        projection.pages_json,
        projection.editor_model_json,
        projection.tree,
        projection.elements,
    )


@pytest.mark.asyncio
async def test_edits_on_elements_a_delete_renumbered_apply_on_the_working_copy(edit_service):
    """A save applies its commands on the working copy, addressed through the
    current references its editor model records, and gives the same result as
    the replay of the whole stream from the base."""
    _, edits, analyses = edit_service
    raw = _shifting_document()
    await _insert_analysis(analyses, SHIFT, raw)
    engine = _CountingEngine()
    service = _service_with_chunks(0, engine=engine)
    initial = await service.load_editor("doc-1", SHIFT, scope=_SCOPE)
    ids = {element.text: element.id for element in initial.projection.elements if element.text}
    first_table, second_table = (
        element.id for element in initial.projection.elements if element.type == "table"
    )

    await service.save(
        "doc-1",
        [
            EditCommand("deleteElement", {"elementId": ids["One"]}),
            EditCommand("deleteElement", {"elementId": first_table}),
        ],
        0,
        SHIFT,
        scope=_SCOPE,
    )
    # The delete renumbered what follows it, under the same logical ids.
    model = json.loads((await edits.find_cache(SHIFT, scope=_SCOPE)).editor_model_json)
    refs = {element["id"]: element["selfRef"] for element in model["elements"]}
    assert ids["Four"] == f"{SHIFT}:#/texts/4" and refs[ids["Four"]] == "#/texts/3"
    assert second_table == f"{SHIFT}:#/tables/1" and refs[second_table] == "#/tables/0"
    assert engine.incremental == []

    second = await service.save(
        "doc-1",
        [
            EditCommand("replaceText", {"elementId": ids["Four"], "text": "Four edited"}),
            EditCommand(
                "moveElement",
                {"elementId": ids["Five"], "targetElementId": ids["Two"], "placement": "before"},
            ),
            EditCommand(
                "editTable",
                {
                    "elementId": second_table,
                    "operation": "setCellText",
                    "row": 0,
                    "col": 0,
                    "text": "E",
                },
            ),
        ],
        2,
        SHIFT,
        scope=_SCOPE,
    )
    assert len(engine.incremental) == 1
    assert _projected_values(second.projection) == _projected_values(
        await _replayed_projection(edits, SHIFT, raw)
    )
    assert "Four edited" in second.job.content_markdown
    assert "| E " in second.job.content_markdown
    assert "Three" in second.job.content_markdown

    third = await service.save(
        "doc-1",
        [
            EditCommand("deleteElement", {"elementId": ids["Zero"]}),
            EditCommand("replaceText", {"elementId": ids["Six"], "text": "Six edited"}),
            EditCommand("mergeText", {"elementIds": [ids["Two"], ids["Three"]], "separator": " "}),
            EditCommand(
                "moveElement",
                {
                    "elementId": ids["Four"],
                    "targetElementId": ids["Section"],
                    "placement": "inside",
                },
            ),
        ],
        5,
        SHIFT,
        scope=_SCOPE,
    )
    assert len(engine.incremental) == 2
    assert _projected_values(third.projection) == _projected_values(
        await _replayed_projection(edits, SHIFT, raw)
    )
    assert engine.replays == 2  # the first load, and the first save (no working copy yet)

    # The same values come back from the working copy, then from a replay.
    reloaded = await _service_with_chunks(0).load_editor("doc-1", SHIFT, scope=_SCOPE)
    assert _projected_values(reloaded.projection) == _projected_values(third.projection)
    async with database.get_connection() as connection:
        await connection.execute(
            "DELETE FROM edited_analysis_cache WHERE analysis_id = ?", (SHIFT,)
        )
        await connection.commit()
    replayed = await _service_with_chunks(0).load_editor("doc-1", SHIFT, scope=_SCOPE)
    assert _projected_values(replayed.projection) == _projected_values(third.projection)


@pytest.mark.asyncio
async def test_preview_applies_on_the_working_copy(edit_service):
    _, edits, analyses = edit_service
    raw = _shifting_document()
    await _insert_analysis(analyses, SHIFT, raw)
    engine = _CountingEngine()
    service = _service_with_chunks(0, engine=engine)
    ids = {
        element.text: element.id
        for element in (await service.load_editor("doc-1", SHIFT, scope=_SCOPE)).projection.elements
        if element.text
    }
    await service.save(
        "doc-1", [EditCommand("deleteElement", {"elementId": ids["Two"]})], 0, SHIFT, scope=_SCOPE
    )
    pending = [EditCommand("replaceText", {"elementId": ids["Three"], "text": "Three edited"})]

    preview = await service.preview("doc-1", pending, SHIFT, scope=_SCOPE)

    assert engine.incremental == [pending]
    commands, _ = resolve_active_edit_commands(
        await edits.list_commands(SHIFT, scope=_SCOPE), pending
    )
    expected = DoclingAnalysisEngine().project(raw, base_analysis_id=SHIFT, commands=commands)
    assert _projected_values(preview.projection) == _projected_values(expected)


@pytest.mark.asyncio
async def test_a_revert_replays_the_stream_from_the_base(edit_service):
    """`setCommandActive` changes an earlier command: the working copy cannot
    be reused, the stream is replayed."""
    _, edits, analyses = edit_service
    raw = _shifting_document()
    await _insert_analysis(analyses, SHIFT, raw)
    engine = _CountingEngine()
    service = _service_with_chunks(0, engine=engine)
    ids = {
        element.text: element.id
        for element in (await service.load_editor("doc-1", SHIFT, scope=_SCOPE)).projection.elements
        if element.text
    }
    await service.save(
        "doc-1", [EditCommand("deleteElement", {"elementId": ids["One"]})], 0, SHIFT, scope=_SCOPE
    )
    replays = engine.replays

    reverted = await service.set_command_active(
        "doc-1", CommandActivation(1, False), 1, SHIFT, scope=_SCOPE
    )

    assert engine.incremental == []
    assert engine.replays == replays + 1
    assert "One" in reverted.job.content_markdown
    assert _projected_values(reverted.projection) == _projected_values(
        await _replayed_projection(edits, SHIFT, raw)
    )


@pytest.mark.asyncio
async def test_a_stale_working_copy_is_not_applied_on(edit_service):
    _, _edits, analyses = edit_service
    raw = _shifting_document()
    await _insert_analysis(analyses, SHIFT, raw)
    engine = _CountingEngine()
    service = _service_with_chunks(0, engine=engine)
    ids = {
        element.text: element.id
        for element in (await service.load_editor("doc-1", SHIFT, scope=_SCOPE)).projection.elements
        if element.text
    }
    await service.save(
        "doc-1", [EditCommand("deleteElement", {"elementId": ids["One"]})], 0, SHIFT, scope=_SCOPE
    )
    async with database.get_connection() as connection:
        await connection.execute(
            "UPDATE edited_analysis_cache SET applied_through_sequence = 0 WHERE analysis_id = ?",
            (SHIFT,),
        )
        await connection.commit()

    saved = await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": ids["Two"], "text": "Two!"})],
        1,
        SHIFT,
        scope=_SCOPE,
    )

    assert engine.incremental == []
    assert "Two!" in saved.job.content_markdown and "One" not in saved.job.content_markdown


@pytest.mark.asyncio
async def test_a_working_copy_that_cannot_be_applied_on_falls_back_to_the_replay(
    edit_service, caplog
):
    _, edits, analyses = edit_service
    raw = _shifting_document()
    await _insert_analysis(analyses, SHIFT, raw)
    service = _service_with_chunks(0)
    ids = {
        element.text: element.id
        for element in (await service.load_editor("doc-1", SHIFT, scope=_SCOPE)).projection.elements
        if element.text
    }
    await service.save(
        "doc-1", [EditCommand("deleteElement", {"elementId": ids["One"]})], 0, SHIFT, scope=_SCOPE
    )
    # A working copy whose model names an element its document does not have.
    cache = await edits.find_cache(SHIFT, scope=_SCOPE)
    model = json.loads(cache.editor_model_json)
    model["elements"][1]["selfRef"] = "#/texts/99"
    async with database.get_connection() as connection:
        await connection.execute(
            "UPDATE edited_analysis_cache SET editor_model_json = ? WHERE analysis_id = ?",
            (json.dumps(model), SHIFT),
        )
        await connection.commit()

    with caplog.at_level(logging.WARNING):
        saved = await service.save(
            "doc-1",
            [EditCommand("replaceText", {"elementId": ids["Two"], "text": "Two!"})],
            1,
            SHIFT,
            scope=_SCOPE,
        )

    assert _projected_values(saved.projection) == _projected_values(
        await _replayed_projection(edits, SHIFT, raw)
    )
    record = next(r for r in caplog.records if "replaying the edit stream" in r.getMessage())
    assert record.editor_operation == "save"
    assert "Two!" not in caplog.text


def test_working_copy_logical_ids_follow_the_current_references():
    """The pitfall: after a delete, `base:#/texts/2` is the item at `#/texts/1`;
    deriving the id again from the edited document would edit the wrong one."""
    raw = _shifting_document()
    engine = DoclingAnalysisEngine()
    deleted = engine.project(
        raw,
        base_analysis_id="base",
        commands=[EditCommand("deleteElement", {"elementId": "base:#/texts/1"})],
    )

    edited = engine.apply_on_cached(
        deleted.document_json,
        base_analysis_id="base",
        editor_model_json=deleted.editor_model_json,
        commands=[EditCommand("replaceText", {"elementId": "base:#/texts/2", "text": "2!"})],
    )

    texts = [element.text for element in edited.elements if element.type == "text"]
    assert texts[:4] == ["Zero", "2!", "Three", "Four"]
    with pytest.raises(AnalysisEditError, match="another analysis"):
        engine.apply_on_cached(
            deleted.document_json,
            base_analysis_id="other",
            editor_model_json=deleted.editor_model_json,
            commands=[],
        )
    with pytest.raises(AnalysisEditError, match="Unknown editor element"):
        engine.apply_on_cached(
            deleted.document_json,
            base_analysis_id="base",
            editor_model_json=deleted.editor_model_json,
            commands=[EditCommand("replaceText", {"elementId": "base:#/texts/1", "text": "x"})],
        )


def test_a_working_copy_that_does_not_match_its_model_is_refused():
    raw = _shifting_document()
    projected = DoclingAnalysisEngine().project(raw, base_analysis_id="base", commands=[])
    model = json.loads(projected.editor_model_json)
    logical_ids = {element["id"]: element["selfRef"] for element in model["elements"]}
    editor = DoclingDocumentEditor()

    missing = dict(logical_ids)
    missing.pop("base:#/texts/3")
    with pytest.raises(AnalysisEditError, match="does not match"):
        editor.apply_on_cached(
            projected.document_json, base_analysis_id="base", logical_ids=missing, commands=[]
        )
    with pytest.raises(AnalysisEditError, match="does not match"):
        editor.apply_on_cached(
            projected.document_json,
            base_analysis_id="base",
            logical_ids={**logical_ids, "base:#/texts/3": "#/texts/42"},
            commands=[],
        )


def _randomized_benchmark_document() -> str:
    """Multi-page fixture with headings, hyphenated text, provenance boxes, and tables."""
    doc = DoclingDocument(name="equivalence-proof")
    for page_no in range(1, 7):
        doc.pages[page_no] = PageItem(page_no=page_no, size=Size(width=595.0, height=842.0))
        doc.add_heading(
            text=f"Heading {page_no}",
            level=1 if page_no % 2 == 1 else 2,
            prov=ProvenanceItem(
                page_no=page_no,
                bbox=BoundingBox(l=50, t=780, r=540, b=750, coord_origin=CoordOrigin.BOTTOMLEFT),
                charspan=(0, 10),
            ),
        )
        for block in range(6):
            text = (
                f"P{page_no} block {block} hyphen-"
                if block % 3 == 0
                else f"P{page_no} item {block}"
            )
            y_top = 720 - block * 50
            doc.add_text(
                label=DocItemLabel.TEXT,
                text=text,
                orig=text,
                prov=ProvenanceItem(
                    page_no=page_no,
                    bbox=BoundingBox(
                        l=50, t=y_top, r=540, b=y_top - 30, coord_origin=CoordOrigin.BOTTOMLEFT
                    ),
                    charspan=(0, len(text)),
                ),
            )
        doc.add_table(
            data=_table([[f"r{r}c{c}p{page_no}" for c in range(4)] for r in range(4)]),
            prov=ProvenanceItem(
                page_no=page_no,
                bbox=BoundingBox(l=50, t=120, r=540, b=40, coord_origin=CoordOrigin.BOTTOMLEFT),
                charspan=(0, 0),
            ),
        )
    return doc.model_dump_json()


def test_randomized_command_streams_match_full_replay_bit_for_bit():
    """Incremental cache application matches full replay bit-for-bit across
    15 deterministic randomized multi-command edit streams."""
    raw = _randomized_benchmark_document()
    engine = DoclingAnalysisEngine()
    rng = random.Random(42)
    base_id = "analysis-eq"
    verified_steps = 0

    for trial in range(15):
        cur = engine.project(raw, base_analysis_id=base_id, commands=[])
        history: list[EditCommand] = []
        title_assigned = False

        for step in range(15):
            texts = [el for el in cur.elements if el.type == "text"]
            headings = [
                el for el in cur.elements if el.type == "section_header" and not el.children
            ]
            leaf_texts = [el for el in texts if not el.children]
            tables = [
                el
                for el in cur.elements
                if el.type == "table"
                and el.table
                and el.table.row_count >= 2
                and el.table.col_count >= 2
            ]
            choice = rng.choice(
                [
                    "replaceText",
                    "setHeadingLevel",
                    "mergeText",
                    "moveElement",
                    "deleteElement",
                    "deleteElements",
                    "editTable",
                ]
            )
            cmd: EditCommand | None = None
            if choice == "replaceText" and texts:
                cmd = EditCommand(
                    "replaceText",
                    {"elementId": rng.choice(texts).id, "text": f"Edited {trial}-{step}"},
                )
            elif choice == "setHeadingLevel" and headings:
                target = rng.choice(headings)
                levels = [1, 2, 3, -1] + ([] if title_assigned else [0])
                level = rng.choice(levels)
                if level == 0:
                    title_assigned = True
                cmd = EditCommand("setHeadingLevel", {"elementId": target.id, "level": level})
            elif choice == "mergeText" and len(leaf_texts) >= 2:
                a, b = rng.sample(leaf_texts, 2)
                cmd = EditCommand("mergeText", {"elementIds": [a.id, b.id], "separator": " "})
            elif choice == "moveElement" and len(leaf_texts) >= 2:
                src = rng.choice(leaf_texts)
                if headings and rng.random() < 0.25:
                    cmd = EditCommand(
                        "moveElement",
                        {
                            "elementId": src.id,
                            "targetElementId": rng.choice(headings).id,
                            "placement": "inside",
                        },
                    )
                else:
                    dst = rng.choice([el for el in leaf_texts if el.id != src.id])
                    cmd = EditCommand(
                        "moveElement",
                        {
                            "elementId": src.id,
                            "targetElementId": dst.id,
                            "placement": rng.choice(["before", "after"]),
                        },
                    )
            elif choice == "deleteElement" and len(texts) > 3:
                cmd = EditCommand("deleteElement", {"elementId": rng.choice(texts).id})
            elif choice == "deleteElements" and len(texts) > 4:
                cmd = EditCommand(
                    "deleteElements",
                    {"elementIds": [el.id for el in rng.sample(texts, 2)]},
                )
            elif choice == "editTable" and tables:
                table = rng.choice(tables)
                assert table.table is not None
                op = rng.choice(
                    [
                        "setCellText",
                        "insertRow",
                        "insertColumn",
                        "setHeaderRow",
                        *(["deleteRow"] if table.table.row_count > 2 else []),
                        *(["deleteColumn"] if table.table.col_count > 2 else []),
                    ]
                )
                if op == "setCellText":
                    cmd = EditCommand(
                        "editTable",
                        {
                            "elementId": table.id,
                            "operation": "setCellText",
                            "row": 0,
                            "col": 0,
                            "text": f"Cell-{step}",
                        },
                    )
                elif op == "insertRow":
                    cmd = EditCommand(
                        "editTable", {"elementId": table.id, "operation": "insertRow", "row": 1}
                    )
                elif op == "insertColumn":
                    cmd = EditCommand(
                        "editTable", {"elementId": table.id, "operation": "insertColumn", "col": 1}
                    )
                elif op == "deleteRow":
                    cmd = EditCommand(
                        "editTable", {"elementId": table.id, "operation": "deleteRow", "row": 1}
                    )
                elif op == "deleteColumn":
                    cmd = EditCommand(
                        "editTable", {"elementId": table.id, "operation": "deleteColumn", "col": 1}
                    )
                else:
                    cmd = EditCommand(
                        "editTable",
                        {
                            "elementId": table.id,
                            "operation": "setHeaderRow",
                            "row": 0,
                            "header": True,
                        },
                    )

            if cmd is None:
                continue

            history.append(cmd)
            inc = engine.apply_on_cached(
                cur.document_json,
                base_analysis_id=base_id,
                editor_model_json=cur.editor_model_json,
                commands=[cmd],
            )
            rep = engine.project(raw, base_analysis_id=base_id, commands=history)
            assert _projected_values(inc) == _projected_values(rep)

            cur = inc
            verified_steps += 1

    assert verified_steps >= 200


@pytest.mark.asyncio
async def test_a_save_returns_the_history_it_appended_to(edit_service):
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "One"})],
        0,
        scope=_SCOPE,
    )

    saved = await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Two"})],
        1,
        scope=_SCOPE,
    )
    assert saved.history == tuple(await service.list_history_entries("doc-1", scope=_SCOPE))
    reverted = await service.set_command_active(
        "doc-1", CommandActivation(1, False), 2, scope=_SCOPE
    )

    assert [(entry.record.sequence, entry.active) for entry in saved.history] == [
        (1, True),
        (2, True),
    ]
    assert reverted.history == tuple(await service.list_history_entries("doc-1", scope=_SCOPE))
    assert [entry.active for entry in reverted.history] == [False, True, None]
    assert len(await edits.list_commands("analysis-1", scope=_SCOPE)) == 3


def test_projection_keeps_the_original_text_after_rendering_the_edited_one(monkeypatch):
    """The exports render the edited text through `orig` for a moment, in place:
    the document gets its `orig` back, even when an export fails."""
    document = DoclingDocument(name="in-place")
    item = document.add_text(label=DocItemLabel.TEXT, text="Original")
    item.text = "Edited"
    logical_ids = {
        f"base:{document.body.self_ref}": document.body.self_ref,
        f"base:{item.self_ref}": item.self_ref,
    }

    projected = DoclingAnalysisProjector().project(
        document, base_analysis_id="base", logical_ids=logical_ids
    )

    assert "Edited" in projected.content_markdown and "Original" not in projected.content_markdown
    assert (item.text, item.orig) == ("Edited", "Original")
    assert '"orig":"Original"' in projected.document_json

    def fail_export(*_args, **_kwargs):
        raise RuntimeError("export failed")

    monkeypatch.setattr(DoclingDocument, "export_to_markdown", fail_export)
    with pytest.raises(RuntimeError, match="export failed"):
        DoclingAnalysisProjector().project(
            document, base_analysis_id="base", logical_ids=logical_ids
        )

    assert (item.text, item.orig) == ("Edited", "Original")


def test_the_editor_refuses_a_dangling_reference_without_a_round_trip():
    """An item outside the body tree escapes `validate_tree`: dangling parent,
    dangling child, and duplicate `self_ref` are still refused."""
    raw, _, _ = _document()

    parent_doc = DoclingDocument.model_validate_json(raw)
    orphan = parent_doc.texts[0]
    parent_doc.body.children = [
        ref for ref in parent_doc.body.children if ref.cref != orphan.self_ref
    ]
    orphan.parent.cref = "#/groups/7"
    with pytest.raises(AnalysisEditError, match="dangling reference #/groups/7"):
        DoclingDocumentEditor._validate(parent_doc)

    child_doc = DoclingDocument.model_validate_json(raw)
    orphan_child = child_doc.texts[0]
    child_doc.body.children = [
        ref for ref in child_doc.body.children if ref.cref != orphan_child.self_ref
    ]
    orphan_child.parent = None
    orphan_child.children.append(RefItem(cref="#/texts/99"))
    with pytest.raises(AnalysisEditError, match="dangling reference #/texts/99"):
        DoclingDocumentEditor._validate(child_doc)

    dup_doc = DoclingDocument.model_validate_json(raw)
    dup_doc.texts[1].self_ref = dup_doc.texts[0].self_ref
    with pytest.raises(AnalysisEditError, match=f"Duplicate ref: {dup_doc.texts[0].self_ref}"):
        DoclingDocumentEditor._validate(dup_doc)


def test_editor_apply_and_projector_project_avoid_round_trip_and_deep_copy(monkeypatch):
    """Editing and projecting do not perform a validation JSON round-trip or deep copy,
    while producing identical output."""
    raw = _realistic_document()
    document = DoclingDocument.model_validate_json(raw)
    paragraph = next(
        item
        for item, _ in document.iterate_items()
        if item.label == DocItemLabel.TEXT and item.text == "[paragraph]"
    )
    commands = [
        EditCommand(
            "replaceText",
            {"elementId": f"base:{paragraph.self_ref}", "text": "[edited paragraph]"},
        )
    ]

    baseline_mutation = DoclingDocumentEditor().apply(
        raw, base_analysis_id="base", commands=commands
    )
    export_copy = baseline_mutation.document.model_copy(deep=True)
    for item in export_copy.texts:
        if item.orig != item.text:
            item.orig = item.text
    expected_json = baseline_mutation.document.model_dump_json()
    expected_markdown = export_copy.export_to_markdown()
    expected_html = export_copy.export_to_html()

    validate_calls = 0
    original_validate = DoclingDocument.model_validate_json

    def counting_validate(*args, **kwargs):
        nonlocal validate_calls
        validate_calls += 1
        return original_validate(*args, **kwargs)

    def forbid_model_copy(*_args, **_kwargs):
        raise AssertionError("DoclingDocument.model_copy should not be called")

    monkeypatch.setattr(DoclingDocument, "model_validate_json", counting_validate)
    monkeypatch.setattr(DoclingDocument, "model_copy", forbid_model_copy)

    mutation = DoclingDocumentEditor().apply(raw, base_analysis_id="base", commands=commands)
    assert validate_calls == 1

    projected = DoclingAnalysisProjector().project(
        mutation.document,
        base_analysis_id="base",
        logical_ids=mutation.logical_ids,
    )
    assert validate_calls == 1
    assert projected.document_json == expected_json
    assert projected.content_markdown == expected_markdown
    assert projected.content_html == expected_html


@pytest.mark.asyncio
async def test_a_cached_load_reads_the_working_copy_back_without_docling(edit_service, monkeypatch):
    """A working copy with its outline is read back as stored: no parsing,
    copy, export or page extraction of its document."""
    service, _edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    ids = {element.text: element.id for element in initial.projection.elements if element.text}
    saved = await service.save(
        "doc-1",
        [
            EditCommand("deleteElement", {"elementId": ids["First"]}),
            EditCommand("replaceText", {"elementId": ids["Second"], "text": "Edited"}),
        ],
        0,
        scope=_SCOPE,
    )

    def refuse(*_args, **_kwargs):
        raise AssertionError("the working copy was projected again")

    monkeypatch.setattr(DoclingDocument, "model_validate_json", refuse)
    monkeypatch.setattr(DoclingDocument, "model_copy", refuse)
    monkeypatch.setattr(DoclingDocument, "export_to_markdown", refuse)
    monkeypatch.setattr(DoclingDocument, "export_to_html", refuse)
    monkeypatch.setattr("infra.docling_projector.extract_pages_detail", refuse)

    reloaded = await _service_with_chunks(0).load_editor("doc-1", scope=_SCOPE)

    assert reloaded.applied_through_sequence == 2
    assert _projection_values(reloaded) == _projection_values(saved)
    assert reloaded.projection.elements == saved.projection.elements


@pytest.mark.asyncio
async def test_a_working_copy_stored_without_its_outline_is_projected_again(
    edit_service, monkeypatch
):
    """A row written before the outline was stored still loads, from its document."""
    service, edits, _ = edit_service
    initial = await service.load_editor("doc-1", scope=_SCOPE)
    text_id = next(element.id for element in initial.projection.elements if element.type == "text")
    saved = await service.save(
        "doc-1",
        [EditCommand("replaceText", {"elementId": text_id, "text": "Edited"})],
        0,
        scope=_SCOPE,
    )
    model = json.loads((await edits.find_cache("analysis-1", scope=_SCOPE)).editor_model_json)
    del model["tree"]
    async with database.get_connection() as connection:
        await connection.execute(
            "UPDATE edited_analysis_cache SET editor_model_json = ? WHERE analysis_id = ?",
            (json.dumps(model), "analysis-1"),
        )
        await connection.commit()
    parsed = []
    original = DoclingDocument.model_validate_json

    def spy(*args, **kwargs):
        parsed.append(True)
        return original(*args, **kwargs)

    replay = Mock(wraps=service._replay)
    service._replay = replay
    monkeypatch.setattr(DoclingDocument, "model_validate_json", spy)

    reloaded = await service.load_editor("doc-1", scope=_SCOPE)

    replay.assert_not_called()
    assert parsed
    assert _projection_values(reloaded) == _projection_values(saved)


def test_the_stored_editor_model_carries_the_outline_the_api_does_not_serve():
    projected = DoclingAnalysisEngine().project(
        _realistic_document(), base_analysis_id="base", commands=[]
    )

    stored = json.loads(projected.editor_model_json)
    assert stored["tree"] and stored["tree"][0].keys() == {"elementId", "type", "label", "children"}
    assert set(projected.read_editor_model()) == {"baseAnalysisId", "elements"}


def _multipage_equivalence_document() -> str:
    """Multi-page fixture with headings, provenance boxes, and tables."""
    doc = DoclingDocument(name="equivalence-proof")
    for page_no in range(1, 5):
        doc.pages[page_no] = PageItem(page_no=page_no, size=Size(width=595.0, height=842.0))
        heading = doc.add_heading(
            text=f"Heading {page_no}",
            level=1 if page_no % 2 == 1 else 2,
            prov=ProvenanceItem(
                page_no=page_no,
                bbox=BoundingBox(l=50, t=780, r=540, b=750, coord_origin=CoordOrigin.BOTTOMLEFT),
                charspan=(0, 10),
            ),
        )
        for block in range(4):
            text = f"Page {page_no} block {block}"
            y_top = 720 - block * 50
            doc.add_text(
                label=DocItemLabel.TEXT,
                text=text,
                orig=text,
                parent=heading if block == 0 else None,
                prov=ProvenanceItem(
                    page_no=page_no,
                    bbox=BoundingBox(
                        l=50, t=y_top, r=540, b=y_top - 30, coord_origin=CoordOrigin.BOTTOMLEFT
                    ),
                    charspan=(0, len(text)),
                ),
            )
        doc.add_table(
            data=_table(
                [[f"r{r}c{c}p{page_no}" for c in range(3)] for r in range(3)], header_row=True
            ),
            prov=ProvenanceItem(
                page_no=page_no,
                bbox=BoundingBox(l=50, t=120, r=540, b=40, coord_origin=CoordOrigin.BOTTOMLEFT),
                charspan=(0, 0),
            ),
        )
    return doc.model_dump_json()


def test_restore_matches_project_bit_for_bit_on_multipage_document(monkeypatch):
    """`_restore` (`project_serialized` with all cache payloads) returns a
    `ProjectedAnalysis` identical bit-for-bit to `project()` without invoking
    Docling parsing, copy, export, or page extraction."""
    raw = _multipage_equivalence_document()
    engine = DoclingAnalysisEngine()
    base_id = "analysis-eq"
    initial = engine.project(raw, base_analysis_id=base_id, commands=[])

    texts = [el for el in initial.elements if el.type == "text" and not el.children]
    headings = [el for el in initial.elements if el.type == "section_header"]
    tables = [el for el in initial.elements if el.type == "table"]

    edited = engine.project(
        raw,
        base_analysis_id=base_id,
        commands=[
            EditCommand("replaceText", {"elementId": texts[0].id, "text": "Edited block 0"}),
            EditCommand("setHeadingLevel", {"elementId": headings[1].id, "level": 3}),
            EditCommand("mergeText", {"elementIds": [texts[1].id, texts[2].id], "separator": " "}),
            EditCommand("deleteElement", {"elementId": texts[3].id}),
            EditCommand(
                "editTable",
                {
                    "elementId": tables[0].id,
                    "operation": "setCellText",
                    "row": 1,
                    "col": 1,
                    "text": "Updated cell",
                },
            ),
        ],
    )

    def refuse(*_args, **_kwargs):
        raise AssertionError("Docling should not run during zero-reparse cache restore")

    monkeypatch.setattr(DoclingDocument, "model_validate_json", refuse)
    monkeypatch.setattr(DoclingDocument, "model_copy", refuse)
    monkeypatch.setattr(DoclingDocument, "export_to_markdown", refuse)
    monkeypatch.setattr(DoclingDocument, "export_to_html", refuse)
    monkeypatch.setattr("infra.docling_projector.extract_pages_detail", refuse)

    for projected in (initial, edited):
        restored = engine.project_serialized(
            projected.document_json,
            base_analysis_id=base_id,
            editor_model_json=projected.editor_model_json,
            content_markdown=projected.content_markdown,
            content_html=projected.content_html,
            pages_json=projected.pages_json,
        )
        assert restored.tree == projected.tree
        assert restored.elements == projected.elements
        assert restored.document_json == projected.document_json
        assert restored.content_markdown == projected.content_markdown
        assert restored.content_html == projected.content_html
        assert restored.pages_json == projected.pages_json
        assert restored.editor_model_json == projected.editor_model_json
        assert restored.read_editor_model() == projected.read_editor_model()
        assert "tree" not in restored.read_editor_model()

    with pytest.raises(ValueError, match="another analysis"):
        engine.project_serialized(
            edited.document_json,
            base_analysis_id="other-analysis",
            editor_model_json=edited.editor_model_json,
            content_markdown=edited.content_markdown,
            content_html=edited.content_html,
            pages_json=edited.pages_json,
        )
