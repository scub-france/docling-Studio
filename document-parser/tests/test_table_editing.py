"""Table correction (#461): the Docling adapter, the `editTable` command
through the editor, the service and its routes, and the database upgrade."""

from __future__ import annotations

import asyncio
import json
import sqlite3

import pytest
from docling_core.types.doc import (
    BoundingBox,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.analysis_edits import router
from api.errors import install_error_handlers
from api.state import AppState, get_app_state
from domain.analysis_editing import AnalysisEditError, CommandActivation, EditCommand
from domain.models import AnalysisJob, AnalysisStatus, Document
from infra.docling_analysis_engine import DoclingAnalysisEngine
from infra.docling_tables import read_grid, write_grid
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from services.analysis_edit_service import ENGINE_VERSION, AnalysisEditService
from services.current_analysis import CurrentAnalysisResolver
from tests.analysis_state_helpers import set_selection

DOC = "doc-1"
ANALYSIS = "analysis-1"
TABLE_ID = f"{ANALYSIS}:#/tables/0"


def _cell(row, col, text, *, row_span=1, col_span=1, header=False, box=True) -> TableCell:
    bbox = (
        BoundingBox(
            l=100 + col * 60,
            t=200 + row * 20,
            r=100 + (col + col_span) * 60,
            b=200 + (row + row_span) * 20,
            coord_origin=CoordOrigin.TOPLEFT,
        )
        if box
        else None
    )
    return TableCell(
        text=text,
        row_span=row_span,
        col_span=col_span,
        start_row_offset_idx=row,
        end_row_offset_idx=row + row_span,
        start_col_offset_idx=col,
        end_col_offset_idx=col + col_span,
        column_header=header,
        bbox=bbox,
    )


def _table_data() -> TableData:
    """A grouped header over two columns, as papers print them:

    |      | MMLU (2 cols)  |
    |      | FP16  | AWQ    |
    | 4B   | 6.77  | 4.76   |
    | 8B   | 5.48  | 4.21   |
    """
    cells = [
        _cell(0, 0, "", header=True),
        _cell(0, 1, "MMLU", col_span=2, header=True),
        _cell(1, 0, "", header=True),
        _cell(1, 1, "FP16", header=True),
        _cell(1, 2, "AWQ", header=True),
        _cell(2, 0, "4B"),
        _cell(2, 1, "6.77"),
        _cell(2, 2, "4.76"),
        _cell(3, 0, "8B"),
        _cell(3, 1, "5.48"),
        _cell(3, 2, "4.21"),
    ]
    return TableData(table_cells=cells, num_rows=4, num_cols=3)


def _document() -> DoclingDocument:
    document = DoclingDocument(name="fixture")
    document.add_page(page_no=1, size=Size(width=600, height=800))
    document.add_text(label=DocItemLabel.TEXT, text="Before the table")
    document.add_table(
        data=_table_data(),
        prov=ProvenanceItem(
            page_no=1,
            bbox=BoundingBox(l=100, t=200, r=280, b=280, coord_origin=CoordOrigin.TOPLEFT),
            charspan=(0, 0),
        ),
    )
    return document


def _texts(grid) -> list[list[str | None]]:
    return [
        [(cell.text if (cell := grid.find_cell(r, c)) else None) for c in range(grid.col_count)]
        for r in range(grid.row_count)
    ]


# --- The Docling adapter ------------------------------------------------------


def test_reading_a_docling_table_gives_its_grid_with_spans_and_headers():
    grid = read_grid(_document().tables[0])

    assert (grid.row_count, grid.col_count) == (4, 3)
    assert _texts(grid) == [
        ["", "MMLU", "MMLU"],
        ["", "FP16", "AWQ"],
        ["4B", "6.77", "4.76"],
        ["8B", "5.48", "4.21"],
    ]
    group = grid.find_cell(0, 2)
    assert (group.col, group.col_span, group.column_header) == (1, 2, True)
    assert grid.find_cell(2, 1).column_header is False


def test_writing_a_grid_back_unchanged_keeps_every_docling_cell():
    table = _document().tables[0]
    before = table.data.model_dump()

    write_grid(table, read_grid(table))

    assert table.data.model_dump() == before


def test_a_merged_cell_gets_the_box_around_its_cells_in_the_table_origin():
    table = _document().tables[0]

    write_grid(table, read_grid(table).merge_cells(2, 1, 2, 2))

    merged = next(cell for cell in table.data.table_cells if cell.text == "6.77 4.76 5.48 4.21")
    assert (merged.row_span, merged.col_span) == (2, 2)
    assert (merged.start_row_offset_idx, merged.end_row_offset_idx) == (2, 4)
    box = merged.bbox
    assert (box.l, box.t, box.r, box.b) == (160, 240, 280, 280)
    assert box.coord_origin == CoordOrigin.TOPLEFT


def test_a_bottom_left_table_keeps_its_origin_through_a_merge():
    document = _document()
    table = document.tables[0]
    flipped = [
        cell.model_copy(update={"bbox": cell.bbox.to_bottom_left_origin(800)})
        for cell in table.data.table_cells
    ]
    table.data = table.data.model_copy(update={"table_cells": flipped})

    write_grid(table, read_grid(table).merge_cells(2, 1, 1, 2))

    merged = next(cell for cell in table.data.table_cells if cell.text == "6.77 4.76")
    assert merged.bbox.coord_origin == CoordOrigin.BOTTOMLEFT
    top_left = merged.bbox.to_top_left_origin(800)
    assert (top_left.l, top_left.t, top_left.r, top_left.b) == (160, 240, 280, 260)


def test_the_grid_docling_computes_follows_the_written_cells():
    table = _document().tables[0]

    write_grid(table, read_grid(table).delete_row(0).insert_column(3))

    assert (table.data.num_rows, table.data.num_cols) == (3, 4)
    assert [[cell.text for cell in row] for row in table.data.grid] == [
        ["", "FP16", "AWQ", ""],
        ["4B", "6.77", "4.76", ""],
        ["8B", "5.48", "4.21", ""],
    ]


def test_a_table_without_boxes_is_read_and_written_without_them():
    document = DoclingDocument(name="plain")
    document.add_table(
        data=TableData(
            table_cells=[_cell(0, 0, "a", box=False), _cell(0, 1, "b", box=False)],
            num_rows=1,
            num_cols=2,
        )
    )
    table = document.tables[0]

    write_grid(table, read_grid(table).merge_cells(0, 0, 1, 2))

    [cell] = table.data.table_cells
    assert (cell.text, cell.col_span, cell.bbox) == ("a b", 2, None)


# --- The command, through the editor engine ----------------------------------


def _project(commands: list[EditCommand]):
    return DoclingAnalysisEngine().project(
        _document().model_dump_json(), base_analysis_id=ANALYSIS, commands=commands
    )


def _table_command(operation: str, **fields) -> EditCommand:
    return EditCommand("editTable", {"elementId": TABLE_ID, "operation": operation, **fields})


def _table_of(projection) -> dict:
    model = projection.read_editor_model()
    return next(element for element in model["elements"] if element["id"] == TABLE_ID)


def test_the_editor_model_carries_the_grid_of_a_table():
    element = _table_of(_project([]))

    assert element["type"] == "table"
    assert element["supportedOperations"] == ["editTable"]
    # Its text is not typed over like a paragraph's; it has no "not editable" reason either.
    assert element["editable"] is False
    assert element["nonEditableReason"] is None
    table = element["table"]
    assert (table["rowCount"], table["colCount"]) == (4, 3)
    assert len(table["cells"]) == 11
    assert table["cells"][1] == {
        "row": 0,
        "col": 1,
        "rowSpan": 1,
        "colSpan": 2,
        "text": "MMLU",
        "columnHeader": True,
        "rowHeader": False,
        "bbox": [160.0, 200.0, 280.0, 220.0],
    }


def test_other_elements_have_no_grid():
    model = _project([]).read_editor_model()

    assert [element["table"] for element in model["elements"] if element["type"] != "table"] == [
        None
    ] * (len(model["elements"]) - 1)


def test_a_cell_correction_reaches_the_markdown_the_html_the_pages_and_the_document():
    projection = _project([_table_command("setCellText", row=2, col=2, text="4.67")])

    assert "4.67" in projection.content_markdown
    assert "4.76" not in projection.content_markdown
    assert "4.67" in projection.content_html
    [page] = json.loads(projection.pages_json)
    table_element = next(element for element in page["elements"] if element["type"] == "table")
    assert "4.67" in table_element["content"]
    document = DoclingDocument.model_validate_json(projection.document_json)
    assert document.tables[0].data.grid[2][2].text == "4.67"
    assert _table_of(projection)["text"].count("4.67") == 1


def test_structure_corrections_apply_in_order():
    projection = _project(
        [
            _table_command("insertRow", row=4),
            _table_command("setCellText", row=4, col=0, text="14B"),
            _table_command("insertColumn", col=3),
            _table_command("setCellText", row=1, col=3, text="GGUF"),
            _table_command("mergeCells", row=0, col=1, rowSpan=1, colSpan=3),
            _table_command("deleteRow", row=3),
        ]
    )

    table = _table_of(projection)["table"]
    assert (table["rowCount"], table["colCount"]) == (4, 4)
    by_slot = {(cell["row"], cell["col"]): cell for cell in table["cells"]}
    assert (by_slot[(0, 1)]["colSpan"], by_slot[(0, 1)]["text"]) == (3, "MMLU")
    assert by_slot[(1, 3)]["text"] == "GGUF"
    # A column inserted under header rows is a header there.
    assert by_slot[(1, 3)]["columnHeader"] is True
    assert by_slot[(3, 0)]["text"] == "14B"
    assert "8B" not in projection.content_markdown


def test_split_and_header_rows_through_the_command():
    projection = _project(
        [
            _table_command("splitCell", row=0, col=1),
            _table_command("setHeaderRow", row=0, header=False),
            _table_command("setHeaderRow", row=2, header=True),
        ]
    )

    cells = _table_of(projection)["table"]["cells"]
    assert len(cells) == 12
    assert [cell["columnHeader"] for cell in cells if cell["row"] == 0] == [False] * 3
    assert [cell["columnHeader"] for cell in cells if cell["row"] == 2] == [True] * 3


@pytest.mark.parametrize(
    ("command", "message"),
    [
        (_table_command("setCellText", row=9, col=0, text="x"), "has no cell"),
        (_table_command("mergeCells", row=0, col=0, rowSpan=1, colSpan=2), "cuts through"),
        (_table_command("splitCell", row=2, col=2), "not merged"),
        (_table_command("deleteRow", row=7), "no row"),
        (_table_command("paint", row=0, col=0), "Unknown table operation"),
        (_table_command("setCellText", row=0, col=0), "needs the text"),
        (
            EditCommand(
                "editTable",
                {
                    "elementId": f"{ANALYSIS}:#/texts/0",
                    "operation": "setCellText",
                    "row": 0,
                    "col": 0,
                    "text": "x",
                },
            ),
            "requires a table element",
        ),
        (
            EditCommand("editTable", {"elementId": "nope", "operation": "deleteRow", "row": 0}),
            "Unknown editor element",
        ),
    ],
)
def test_a_correction_that_does_not_fit_is_refused_with_its_reason(command, message):
    with pytest.raises(AnalysisEditError, match=message):
        _project([command])


def test_a_table_cannot_lose_its_last_row_or_column():
    rows = [_table_command("deleteRow", row=0)] * 4
    cols = [_table_command("deleteColumn", col=0)] * 3

    with pytest.raises(AnalysisEditError, match="last row"):
        _project(rows)
    with pytest.raises(AnalysisEditError, match="last column"):
        _project(cols)


def test_a_table_docling_read_without_any_cell_is_built_from_nothing():
    """Docling sometimes finds where a table is and none of its cells (0 x 0):
    the grid starts with a first row, then grows and fills like any other."""
    document = DoclingDocument(name="empty-table")
    document.add_page(page_no=1, size=Size(width=600, height=800))
    document.add_table(
        data=TableData(table_cells=[], num_rows=0, num_cols=0),
        prov=ProvenanceItem(
            page_no=1,
            bbox=BoundingBox(l=50, t=100, r=550, b=700, coord_origin=CoordOrigin.TOPLEFT),
            charspan=(0, 0),
        ),
    )
    engine = DoclingAnalysisEngine()
    source = document.model_dump_json()

    untouched = _table_of(engine.project(source, base_analysis_id=ANALYSIS, commands=[]))
    assert untouched["table"] == {"rowCount": 0, "colCount": 0, "cells": []}
    assert untouched["supportedOperations"] == ["editTable"]

    built = engine.project(
        source,
        base_analysis_id=ANALYSIS,
        commands=[
            _table_command("insertRow", row=0),
            _table_command("insertColumn", col=1),
            _table_command("insertRow", row=1),
            _table_command("setCellText", row=0, col=0, text="Code"),
            _table_command("setCellText", row=0, col=1, text="Meaning"),
            _table_command("setCellText", row=1, col=0, text="E1"),
            _table_command("setCellText", row=1, col=1, text="Stand-by"),
            _table_command("setHeaderRow", row=0, header=True),
        ],
    )

    table = _table_of(built)["table"]
    assert (table["rowCount"], table["colCount"]) == (2, 2)
    assert [cell["text"] for cell in table["cells"]] == ["Code", "Meaning", "E1", "Stand-by"]
    assert "| Code" in built.content_markdown
    assert "Stand-by" in built.content_markdown
    grid = DoclingDocument.model_validate_json(built.document_json).tables[0].data
    assert (grid.num_rows, grid.num_cols) == (2, 2)

    with pytest.raises(AnalysisEditError, match="cannot be inserted at position 2"):
        engine.project(
            source, base_analysis_id=ANALYSIS, commands=[_table_command("insertRow", row=1)]
        )


def test_text_commands_still_refuse_a_table():
    with pytest.raises(AnalysisEditError, match="replaceText requires a text item"):
        _project([EditCommand("replaceText", {"elementId": TABLE_ID, "text": "x"})])


# --- The service and its routes ----------------------------------------------


async def _seed_service() -> AnalysisEditService:
    await database.init_db()
    documents = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    state = SqliteDocumentAnalysisRepository()
    await documents.insert(Document(id=DOC, filename="fixture.pdf", storage_path="/tmp/f.pdf"))
    job = AnalysisJob(
        id=ANALYSIS,
        document_id=DOC,
        status=AnalysisStatus.COMPLETED,
        content_markdown="",
        content_html="",
        pages_json="[]",
        document_json=_document().model_dump_json(),
    )
    await analyses.insert(job)
    await analyses.update_status(job)
    await set_selection(DOC, ANALYSIS)
    return AnalysisEditService(
        analysis_repo=analyses,
        document_repo=documents,
        analysis_state_repo=state,
        current_analysis=CurrentAnalysisResolver(state_repo=state, analysis_repo=analyses),
        edit_repo=SqliteAnalysisEditRepository(),
        engine=DoclingAnalysisEngine(),
    )


@pytest.fixture
async def service(tmp_path, monkeypatch) -> AnalysisEditService:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "tables.db"))
    return await _seed_service()


async def test_a_saved_table_correction_survives_a_reload_and_can_be_reverted(service):
    await service.save(
        DOC,
        [
            _table_command("setCellText", row=2, col=2, text="4.67"),
            _table_command("deleteRow", row=3),
        ],
        0,
    )

    reloaded = await service.load_editor(DOC)
    assert reloaded.applied_through_sequence == 2
    assert "4.67" in reloaded.projection.content_markdown
    assert _table_of(reloaded.projection)["table"]["rowCount"] == 3

    # Revert the row deletion: the row is back, the cell correction stays.
    reverted = await service.set_command_active(
        DOC, CommandActivation(target_sequence=2, active=False), 2
    )
    assert _table_of(reverted.projection)["table"]["rowCount"] == 4
    assert "4.67" in reverted.projection.content_markdown
    assert "8B" in reverted.projection.content_markdown


async def _set_active(service, sequence: int, active: bool, expected: int):
    return await service.set_command_active(DOC, CommandActivation(sequence, active), expected)


async def test_a_row_cannot_be_reverted_under_a_correction_made_below_it(service):
    commands = [
        _table_command("insertRow", row=1),
        _table_command("setCellText", row=3, col=0, text="Fixed"),
    ]
    saved = await service.save(DOC, commands, 0)

    with pytest.raises(AnalysisEditError, match=r"Cannot revert edit #1.*edit #2"):
        await _set_active(service, 1, False, 2)
    assert (await service.load_editor(DOC)).job.document_json == saved.job.document_json

    # The dependent edit first, then the row, as Undo does; Redo the other way.
    await _set_active(service, 2, False, 2)
    await _set_active(service, 1, False, 3)
    with pytest.raises(AnalysisEditError, match=r"Cannot reapply edit #2.*edit #1"):
        await _set_active(service, 2, True, 4)
    await _set_active(service, 1, True, 4)
    redone = await _set_active(service, 2, True, 5)
    assert redone.job.document_json == saved.job.document_json


async def test_a_row_cannot_be_reapplied_above_a_correction_made_without_it(service):
    await service.save(DOC, [_table_command("insertRow", row=1)], 0)
    await _set_active(service, 1, False, 1)
    await service.save(DOC, [_table_command("setCellText", row=2, col=0, text="Fixed")], 2)

    with pytest.raises(AnalysisEditError, match=r"Cannot reapply edit #1.*without edit #1"):
        await _set_active(service, 1, True, 3)


async def test_a_row_can_be_reverted_when_the_later_corrections_are_above_it(service):
    commands = [
        _table_command("insertRow", row=3),
        _table_command("setCellText", row=2, col=0, text="Fixed"),
    ]
    await service.save(DOC, commands, 0)

    reverted = await _set_active(service, 1, False, 2)
    assert "Fixed" in reverted.projection.content_markdown


async def test_a_preview_changes_nothing_that_is_saved(service):
    preview = await service.preview(DOC, [_table_command("deleteColumn", col=2)])

    assert _table_of(preview.projection)["table"]["colCount"] == 2
    assert _table_of((await service.load_editor(DOC)).projection)["table"]["colCount"] == 3
    assert await service.list_history(DOC) == []


async def test_a_refused_correction_saves_nothing(service):
    with pytest.raises(AnalysisEditError):
        await service.save(
            DOC,
            [
                _table_command("setCellText", row=2, col=2, text="4.67"),
                _table_command("splitCell", row=2, col=2),
            ],
            0,
        )

    assert await service.list_history(DOC) == []
    assert "4.76" in (await service.load_editor(DOC)).projection.content_markdown


async def test_the_working_copy_of_an_older_engine_is_not_trusted(service):
    """A cache projected before tables had a grid holds none: it is replayed."""
    await service.save(DOC, [_table_command("setCellText", row=2, col=2, text="4.67")], 0)
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute("UPDATE analysis_edit_streams SET engine_version = 'analysis-editor-1'")
        db.execute("UPDATE edited_analysis_cache SET editor_model_json = '{\"elements\": []}'")

    reloaded = await service.load_editor(DOC)

    assert ENGINE_VERSION != "analysis-editor-1"
    assert _table_of(reloaded.projection)["table"]["rowCount"] == 4
    assert "4.67" in reloaded.projection.content_markdown


BASE = f"/api/documents/{DOC}"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "tables-api.db"))
    edit_service = asyncio.run(_seed_service())
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_app_state] = lambda: AppState(analysis_edit_service=edit_service)
    with TestClient(app) as test_client:
        yield test_client


def _api_table(body: dict) -> dict:
    return next(element for element in body["model"]["elements"] if element["id"] == TABLE_ID)


def test_the_editor_route_answers_the_grid_and_other_elements_answer_null(client):
    body = client.get(f"{BASE}/analysis-editor").json()

    table = _api_table(body)
    assert set(table["table"]) == {"rowCount", "colCount", "cells"}
    assert set(table["table"]["cells"][0]) == {
        "row",
        "col",
        "rowSpan",
        "colSpan",
        "text",
        "columnHeader",
        "rowHeader",
        "bbox",
    }
    assert all(
        element["table"] is None
        for element in body["model"]["elements"]
        if element["type"] != "table"
    )


def test_preview_then_save_a_cell_through_the_routes(client):
    command = {
        "type": "editTable",
        "elementId": TABLE_ID,
        "operation": "setCellText",
        "row": 3,
        "col": 1,
        "text": "5.84",
    }

    preview = client.post(
        f"{BASE}/analysis-edits/preview",
        json={"commands": [command], "expectedAppliedThroughSequence": 0},
    )
    assert preview.status_code == 200
    assert "5.84" in preview.json()["result"]["contentMarkdown"]

    saved = client.post(
        f"{BASE}/analysis-edits", json={"commands": [command], "expectedAppliedThroughSequence": 0}
    )
    assert saved.status_code == 200
    assert saved.json()["appliedThroughSequence"] == 1

    [entry] = client.get(f"{BASE}/analysis-edits/history").json()
    assert entry["commandType"] == "editTable"
    # Every key of the command, null where the operation has no use for it.
    assert entry["payload"] == {
        "elementId": TABLE_ID,
        "operation": "setCellText",
        "row": 3,
        "col": 1,
        "rowSpan": None,
        "colSpan": None,
        "text": "5.84",
        "header": None,
    }


@pytest.mark.parametrize(
    "fields",
    [
        {"operation": "setCellText", "row": 0, "col": 0},
        {"operation": "setCellText", "row": 0, "text": "x"},
        {"operation": "mergeCells", "row": 0, "col": 0, "rowSpan": 2},
        {"operation": "insertRow"},
        {"operation": "deleteColumn", "row": 1},
        {"operation": "setHeaderRow", "row": 0},
        {"operation": "paint", "row": 0, "col": 0},
        {"operation": "setCellText", "row": -1, "col": 0, "text": "x"},
        {"operation": "mergeCells", "row": 0, "col": 0, "rowSpan": 0, "colSpan": 2},
        {"operation": "setCellText", "row": 1.5, "col": 0, "text": "x"},
        {"row": 0, "col": 0, "text": "x"},
    ],
)
def test_a_command_missing_what_its_operation_needs_is_a_422(client, fields):
    response = client.post(
        f"{BASE}/analysis-edits/preview",
        json={
            "commands": [{"type": "editTable", "elementId": TABLE_ID, **fields}],
            "expectedAppliedThroughSequence": 0,
        },
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("fields", "detail"),
    [
        ({"operation": "splitCell", "row": 2, "col": 2}, "This cell is not merged"),
        ({"operation": "deleteRow", "row": 12}, "The table has no row 13"),
        (
            {"operation": "mergeCells", "row": 0, "col": 0, "rowSpan": 1, "colSpan": 2},
            "The selection cuts through a merged cell: include it whole, or split it first",
        ),
    ],
)
def test_a_correction_the_table_refuses_is_a_400_that_says_why(client, fields, detail):
    response = client.post(
        f"{BASE}/analysis-edits",
        json={
            "commands": [{"type": "editTable", "elementId": TABLE_ID, **fields}],
            "expectedAppliedThroughSequence": 0,
        },
    )

    assert response.status_code == 400
    assert response.json() == {"detail": detail}


# --- The database upgrade -----------------------------------------------------

_OLD_COMMANDS_TABLE = """
CREATE TABLE analysis_edit_commands (
    id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL REFERENCES analysis_edit_streams(analysis_id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL CHECK(sequence > 0),
    command_version INTEGER NOT NULL CHECK(command_version > 0),
    command_type TEXT NOT NULL CHECK(command_type IN
        ('replaceText','mergeText','setHeadingLevel','moveElement','deleteElement','deleteElements',
         'setCommandActive')),
    payload_json TEXT NOT NULL,
    previous_hash TEXT,
    command_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(analysis_id, sequence),
    UNIQUE(analysis_id, command_hash)
);
"""


async def test_an_older_database_learns_the_new_command_type_and_keeps_its_edits(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "old.db"))
    service = await _seed_service()
    await service.save(DOC, [_table_command("setCellText", row=2, col=1, text="6.70")], 0)
    # Put the database back as 0.7.4 left it: the old CHECK, one text edit.
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute("DROP TABLE analysis_edit_commands")
        db.executescript(_OLD_COMMANDS_TABLE)
        db.execute(
            "INSERT INTO analysis_edit_commands VALUES "
            "('c1', ?, 1, 1, 'replaceText', '{}', NULL, 'h1', '2026-11-01T10:00:00')",
            (ANALYSIS,),
        )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO analysis_edit_commands VALUES "
                "('c2', ?, 2, 1, 'editTable', '{}', 'h1', 'h2', '2026-11-01T10:00:00')",
                (ANALYSIS,),
            )

    await database.init_db()
    await database.init_db()  # idempotent

    with sqlite3.connect(database.DB_PATH) as db:
        rows = db.execute(
            "SELECT id, sequence, command_type, command_hash FROM analysis_edit_commands"
        ).fetchall()
        assert rows == [("c1", 1, "replaceText", "h1")]
        db.execute(
            "INSERT INTO analysis_edit_commands VALUES "
            "('c2', ?, 2, 1, 'editTable', '{}', 'h1', 'h2', '2026-11-01T10:00:00')",
            (ANALYSIS,),
        )
        # The rules of the table came along: sequences stay unique, unknown types refused.
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO analysis_edit_commands VALUES "
                "('c3', ?, 2, 1, 'replaceText', '{}', 'h2', 'h3', '2026-11-01T10:00:00')",
                (ANALYSIS,),
            )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO analysis_edit_commands VALUES "
                "('c4', ?, 3, 1, 'paintTable', '{}', 'h2', 'h4', '2026-11-01T10:00:00')",
                (ANALYSIS,),
            )
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "analysis_edit_commands_rebuilt" not in tables


async def test_a_fresh_database_stores_table_commands(service):
    await service.save(DOC, [_table_command("insertRow", row=0)], 0)

    [record] = await service.list_history(DOC)
    assert record.command.command_type == "editTable"
    assert record.command.payload["operation"] == "insertRow"


def test_every_command_type_of_the_domain_is_one_the_database_stores():
    from typing import get_args

    from domain.analysis_editing import CommandType

    assert set(database._EDIT_COMMAND_TYPES) == set(get_args(CommandType))
