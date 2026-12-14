"""The table grid and its corrections (#461): pure rules, no Docling."""

from __future__ import annotations

import pytest

from domain.table_grid import (
    MAX_CELL_TEXT_LENGTH,
    GridCell,
    TableEditError,
    TableGrid,
    apply_table_operation,
)


def grid(rows: list[list[str]]) -> TableGrid:
    """A dense grid from rows of texts, one cell per slot."""
    cells = tuple(
        GridCell(r, c, text=text) for r, row in enumerate(rows) for c, text in enumerate(row)
    )
    return TableGrid(len(rows), len(rows[0]), cells)


def texts(table: TableGrid) -> list[list[str]]:
    """The grid as rows of texts: a merged cell shows in each slot it covers,
    an uncovered slot as None."""
    return [
        [
            (cell.text if (cell := table.find_cell(r, c)) is not None else None)
            for c in range(table.col_count)
        ]
        for r in range(table.row_count)
    ]


def assert_sound(table: TableGrid) -> None:
    """No cell outside the grid, no two cells on one slot, reading order kept."""
    seen: set[tuple[int, int]] = set()
    for cell in table.cells:
        assert cell.row_span >= 1 and cell.col_span >= 1
        assert cell.row >= 0 and cell.row_end <= table.row_count, cell
        assert cell.col >= 0 and cell.col_end <= table.col_count, cell
        slots = {
            (r, c) for r in range(cell.row, cell.row_end) for c in range(cell.col, cell.col_end)
        }
        assert not slots & seen, f"two cells on {slots & seen}"
        seen |= slots
    assert list(table.cells) == sorted(table.cells, key=lambda cell: (cell.row, cell.col))


BASE = [["a", "b", "c"], ["d", "e", "f"], ["g", "h", "i"]]

# --- content -----------------------------------------------------------------


def test_set_cell_text_replaces_one_cell_and_leaves_the_grid_it_was_given():
    before = grid(BASE)

    after = before.set_cell_text(1, 1, "E!")

    assert texts(after) == [["a", "b", "c"], ["d", "E!", "f"], ["g", "h", "i"]]
    assert texts(before) == BASE
    assert_sound(after)


def test_set_cell_text_on_a_merged_cell_reaches_it_through_any_of_its_slots():
    merged = grid(BASE).merge_cells(0, 0, 1, 2)

    after = merged.set_cell_text(0, 1, "AB")

    assert after.find_cell(0, 0).text == "AB"
    assert after.find_cell(0, 0).col_span == 2
    assert_sound(after)


def test_set_cell_text_creates_the_cell_of_an_uncovered_slot():
    sparse = TableGrid(2, 2, (GridCell(0, 0, text="a"),))

    after = sparse.set_cell_text(1, 1, "new")

    assert texts(after) == [["a", None], [None, "new"]]
    assert_sound(after)


def test_set_cell_text_keeps_the_marks_of_the_cell():
    table = TableGrid(1, 1, (GridCell(0, 0, text="h", column_header=True, bbox=(1, 2, 3, 4)),))

    cell = table.set_cell_text(0, 0, "H").find_cell(0, 0)

    assert (cell.text, cell.column_header, cell.bbox) == ("H", True, (1, 2, 3, 4))


@pytest.mark.parametrize(("row", "col"), [(-1, 0), (0, -1), (3, 0), (0, 3)])
def test_a_slot_outside_the_table_is_refused(row, col):
    with pytest.raises(TableEditError, match="has no cell"):
        grid(BASE).set_cell_text(row, col, "x")


def test_a_text_too_long_is_refused():
    with pytest.raises(TableEditError, match="too long"):
        grid(BASE).set_cell_text(0, 0, "x" * (MAX_CELL_TEXT_LENGTH + 1))


# --- merge and split ---------------------------------------------------------


def test_merge_joins_the_texts_in_reading_order():
    after = grid(BASE).merge_cells(0, 1, 2, 2)

    cell = after.find_cell(0, 1)
    assert (cell.row, cell.col, cell.row_span, cell.col_span) == (0, 1, 2, 2)
    assert cell.text == "b c e f"
    assert texts(after) == [
        ["a", "b c e f", "b c e f"],
        ["d", "b c e f", "b c e f"],
        ["g", "h", "i"],
    ]
    assert len(after.cells) == 6
    assert_sound(after)


def test_merge_skips_empty_texts_and_keeps_the_marks_of_the_first_cell():
    table = TableGrid(
        1,
        3,
        (
            GridCell(0, 0, text="MMLU", column_header=True),
            GridCell(0, 1, text="  "),
            GridCell(0, 2, text="points"),
        ),
    )

    cell = table.merge_cells(0, 0, 1, 3).find_cell(0, 0)

    assert cell.text == "MMLU points"
    assert cell.column_header is True


def test_merge_takes_the_box_around_its_cells_or_none_when_one_is_unknown():
    boxed = TableGrid(
        1, 2, (GridCell(0, 0, bbox=(10, 10, 20, 20)), GridCell(0, 1, bbox=(20, 8, 35, 22)))
    )
    half = TableGrid(1, 2, (GridCell(0, 0, bbox=(10, 10, 20, 20)), GridCell(0, 1)))

    assert boxed.merge_cells(0, 0, 1, 2).find_cell(0, 0).bbox == (10, 8, 35, 22)
    assert half.merge_cells(0, 0, 1, 2).find_cell(0, 0).bbox is None


def test_merge_can_swallow_a_merged_cell_whole():
    table = grid(BASE).merge_cells(0, 0, 1, 2)

    after = table.merge_cells(0, 0, 2, 2)

    assert after.find_cell(1, 1).text == "a b d e"
    assert_sound(after)


def test_merge_that_would_cut_a_merged_cell_is_refused():
    table = grid(BASE).merge_cells(0, 0, 1, 2)

    with pytest.raises(TableEditError, match="cuts through a merged cell"):
        table.merge_cells(0, 1, 2, 1)


def test_merge_over_uncovered_slots_makes_a_cell_there():
    sparse = TableGrid(2, 2, (GridCell(1, 1, text="x"),))

    after = sparse.merge_cells(0, 0, 2, 2)

    assert after.cells == (GridCell(0, 0, 2, 2, text="x"),)


@pytest.mark.parametrize(
    ("row", "col", "row_span", "col_span"),
    [(0, 0, 1, 1), (0, 0, 0, 2), (0, 0, 2, -1), (2, 2, 2, 1), (0, 2, 1, 2)],
)
def test_a_merge_of_one_cell_or_past_the_table_is_refused(row, col, row_span, col_span):
    with pytest.raises(TableEditError):
        grid(BASE).merge_cells(row, col, row_span, col_span)


def test_split_gives_back_the_slots_with_the_text_in_the_first():
    merged = grid(BASE).merge_cells(0, 0, 2, 2)

    after = merged.split_cell(1, 1)

    assert texts(after) == [["a b d e", "", "c"], ["", "", "f"], ["g", "h", "i"]]
    assert len(after.cells) == 9
    assert_sound(after)


def test_split_keeps_the_header_marks_and_drops_the_box_of_the_whole():
    table = TableGrid(
        1, 2, (GridCell(0, 0, 1, 2, text="h", column_header=True, bbox=(0, 0, 9, 9)),)
    )

    left, right = table.split_cell(0, 0).cells

    assert (left.column_header, right.column_header) == (True, True)
    assert (left.bbox, right.bbox) == (None, None)


def test_merge_then_split_is_not_an_undo_but_stays_sound():
    after = grid(BASE).merge_cells(0, 0, 3, 3).split_cell(2, 2)

    assert after.row_count == 3 and after.col_count == 3
    assert len(after.cells) == 9
    assert_sound(after)


@pytest.mark.parametrize(("row", "col"), [(0, 0), (2, 2)])
def test_a_cell_that_is_not_merged_cannot_be_split(row, col):
    with pytest.raises(TableEditError, match="not merged"):
        grid(BASE).split_cell(row, col)


def test_an_uncovered_slot_cannot_be_split():
    with pytest.raises(TableEditError, match="not merged"):
        TableGrid(1, 2, (GridCell(0, 0),)).split_cell(0, 1)


# --- rows --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("index", "expected"),
    [
        (0, [["", "", ""], *BASE]),
        (1, [BASE[0], ["", "", ""], BASE[1], BASE[2]]),
        (3, [*BASE, ["", "", ""]]),
    ],
    ids=["first", "middle", "after the last"],
)
def test_insert_row_adds_an_empty_row(index, expected):
    after = grid(BASE).insert_row(index)

    assert texts(after) == expected
    assert_sound(after)


def test_insert_row_inside_a_merged_cell_grows_it():
    table = grid(BASE).merge_cells(0, 0, 2, 1)

    after = table.insert_row(1)

    tall = after.find_cell(0, 0)
    assert (tall.row, tall.row_span, tall.text) == (0, 3, "a d")
    assert texts(after)[1] == ["a d", "", ""]
    assert_sound(after)


def test_insert_row_at_the_edge_of_a_merged_cell_leaves_it_alone():
    table = grid(BASE).merge_cells(0, 0, 2, 1)

    above = table.insert_row(0)
    below = table.insert_row(2)

    assert above.find_cell(1, 0).row_span == 2
    assert below.find_cell(0, 0).row_span == 2
    assert texts(below)[2] == ["", "", ""]
    assert_sound(above)
    assert_sound(below)


@pytest.mark.parametrize("index", [-1, 4])
def test_a_row_cannot_be_inserted_outside_the_table(index):
    with pytest.raises(TableEditError):
        grid(BASE).insert_row(index)


@pytest.mark.parametrize(
    ("index", "expected"),
    [(0, [BASE[1], BASE[2]]), (1, [BASE[0], BASE[2]]), (2, [BASE[0], BASE[1]])],
)
def test_delete_row_removes_it_and_closes_the_gap(index, expected):
    after = grid(BASE).delete_row(index)

    assert texts(after) == expected
    assert_sound(after)


def test_delete_row_shrinks_a_cell_merged_over_it_and_keeps_its_text():
    table = grid(BASE).merge_cells(0, 0, 3, 1)

    for index in (0, 1, 2):
        after = table.delete_row(index)
        tall = after.find_cell(0, 0)
        assert (tall.row, tall.row_span, tall.text) == (0, 2, "a d g")
        assert after.row_count == 2
        assert_sound(after)


def test_the_last_row_cannot_be_deleted():
    with pytest.raises(TableEditError, match="last row"):
        grid([["only"]]).delete_row(0)


@pytest.mark.parametrize("index", [-1, 3])
def test_a_row_the_table_does_not_have_cannot_be_deleted(index):
    with pytest.raises(TableEditError, match="no row"):
        grid(BASE).delete_row(index)


def test_insert_then_delete_the_same_row_gives_the_table_back():
    assert texts(grid(BASE).insert_row(1).delete_row(1)) == BASE


# --- a table read without any cell -------------------------------------------

EMPTY = TableGrid(0, 0, ())


def test_the_first_row_of_an_empty_table_brings_its_first_column():
    after = EMPTY.insert_row(0)

    assert (after.row_count, after.col_count) == (1, 1)
    assert texts(after) == [[""]]
    assert_sound(after)


def test_the_first_column_of_an_empty_table_brings_its_first_row():
    after = EMPTY.insert_column(0)

    assert (after.row_count, after.col_count) == (1, 1)
    assert texts(after) == [[""]]
    assert_sound(after)


def test_an_empty_table_grows_into_a_grid_that_can_be_filled():
    after = (
        EMPTY.insert_row(0)
        .insert_column(1)
        .insert_row(1)
        .set_cell_text(0, 0, "Code")
        .set_cell_text(1, 1, "Check the flow")
        .set_header_row(0, True)
    )

    assert texts(after) == [["Code", ""], ["", "Check the flow"]]
    assert [cell.column_header for cell in after.cells] == [True, True, False, False]
    assert_sound(after)


@pytest.mark.parametrize(
    "operation",
    [
        lambda t: t.insert_row(1),
        lambda t: t.insert_column(1),
        lambda t: t.set_cell_text(0, 0, "x"),
        lambda t: t.merge_cells(0, 0, 1, 2),
        lambda t: t.split_cell(0, 0),
        lambda t: t.delete_row(0),
        lambda t: t.delete_column(0),
        lambda t: t.set_header_row(0, True),
    ],
    ids=[
        "row past the end",
        "column past the end",
        "text",
        "merge",
        "split",
        "delete row",
        "delete column",
        "header",
    ],
)
def test_an_empty_table_refuses_what_needs_a_cell(operation):
    with pytest.raises(TableEditError):
        operation(EMPTY)


# --- columns -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("index", "expected_first_row"),
    [(0, ["", "a", "b", "c"]), (2, ["a", "b", "", "c"]), (3, ["a", "b", "c", ""])],
)
def test_insert_column_adds_an_empty_column(index, expected_first_row):
    after = grid(BASE).insert_column(index)

    assert texts(after)[0] == expected_first_row
    assert after.col_count == 4
    assert_sound(after)


def test_insert_column_inside_a_merged_cell_grows_it():
    table = grid(BASE).merge_cells(0, 0, 1, 2)

    after = table.insert_column(1)

    wide = after.find_cell(0, 0)
    assert (wide.col, wide.col_span, wide.text) == (0, 3, "a b")
    assert texts(after)[1] == ["d", "", "e", "f"]
    assert_sound(after)


def test_a_column_inserted_under_a_header_row_is_a_header_there():
    table = grid(BASE).set_header_row(0, True)

    after = table.insert_column(1)

    assert after.find_cell(0, 1).column_header is True
    assert after.find_cell(1, 1).column_header is False


def test_delete_column_removes_it_and_shrinks_a_cell_merged_over_it():
    table = grid(BASE).merge_cells(0, 0, 1, 3)

    after = table.delete_column(1)

    wide = after.find_cell(0, 0)
    assert (wide.col_span, wide.text) == (2, "a b c")
    assert texts(after)[1:] == [["d", "f"], ["g", "i"]]
    assert_sound(after)


def test_the_last_column_cannot_be_deleted():
    with pytest.raises(TableEditError, match="last column"):
        grid([["only"], ["one"]]).delete_column(0)


@pytest.mark.parametrize("index", [-1, 3])
def test_a_column_the_table_does_not_have_cannot_be_deleted(index):
    with pytest.raises(TableEditError, match="no column"):
        grid(BASE).delete_column(index)


@pytest.mark.parametrize("index", [-1, 4])
def test_a_column_cannot_be_inserted_outside_the_table(index):
    with pytest.raises(TableEditError):
        grid(BASE).insert_column(index)


# --- header rows -------------------------------------------------------------


def test_set_header_row_marks_and_unmarks_the_cells_of_that_row_only():
    marked = grid(BASE).set_header_row(1, True)

    assert [cell.column_header for cell in marked.cells] == [False] * 3 + [True] * 3 + [False] * 3

    cleared = marked.set_header_row(1, False)
    assert not any(cell.column_header for cell in cleared.cells)


def test_set_header_row_makes_header_cells_of_the_uncovered_slots():
    sparse = TableGrid(1, 3, (GridCell(0, 1, text="b"),))

    after = sparse.set_header_row(0, True)

    assert [(cell.col, cell.column_header) for cell in after.cells] == [
        (0, True),
        (1, True),
        (2, True),
    ]
    assert_sound(after)


def test_set_header_row_leaves_alone_a_cell_merged_down_from_the_row_above():
    table = grid(BASE).merge_cells(0, 0, 2, 1)

    after = table.set_header_row(1, True)

    assert after.find_cell(0, 0).column_header is False
    assert after.find_cell(1, 1).column_header is True
    assert_sound(after)


@pytest.mark.parametrize("index", [-1, 3])
def test_a_row_the_table_does_not_have_cannot_be_a_header(index):
    with pytest.raises(TableEditError, match="no row"):
        grid(BASE).set_header_row(index, True)


# --- the command payload -----------------------------------------------------


@pytest.mark.parametrize(
    ("payload", "check"),
    [
        (
            {"operation": "setCellText", "row": 0, "col": 0, "text": "A"},
            lambda t: t.find_cell(0, 0).text == "A",
        ),
        (
            {"operation": "mergeCells", "row": 0, "col": 0, "rowSpan": 1, "colSpan": 2},
            lambda t: t.find_cell(0, 1).col_span == 2,
        ),
        ({"operation": "insertRow", "row": 3}, lambda t: t.row_count == 4),
        ({"operation": "deleteRow", "row": 0}, lambda t: t.row_count == 2),
        ({"operation": "insertColumn", "col": 0}, lambda t: t.col_count == 4),
        ({"operation": "deleteColumn", "col": 2}, lambda t: t.col_count == 2),
        (
            {"operation": "setHeaderRow", "row": 0, "header": True},
            lambda t: t.find_cell(0, 2).column_header,
        ),
    ],
    ids=lambda value: value.get("operation") if isinstance(value, dict) else "",
)
def test_a_payload_names_its_operation(payload, check):
    assert check(apply_table_operation(grid(BASE), payload))


def test_split_through_a_payload():
    merged = grid(BASE).merge_cells(0, 0, 1, 2)

    after = apply_table_operation(merged, {"operation": "splitCell", "row": 0, "col": 1})

    assert len(after.cells) == 9


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"operation": "paint"},
        {"operation": "setCellText", "row": 0, "col": 0},
        {"operation": "setCellText", "row": 0, "col": 0, "text": 3},
        {"operation": "setCellText", "row": "0", "col": 0, "text": "x"},
        {"operation": "setCellText", "row": True, "col": 0, "text": "x"},
        {"operation": "setCellText", "row": 0.5, "col": 0, "text": "x"},
        {"operation": "mergeCells", "row": 0, "col": 0, "rowSpan": 2},
        {"operation": "insertRow"},
        {"operation": "deleteColumn", "row": 0},
        {"operation": "setHeaderRow", "row": 0},
        {"operation": "setHeaderRow", "row": 0, "header": "yes"},
    ],
)
def test_a_payload_missing_what_its_operation_needs_is_refused(payload):
    with pytest.raises(TableEditError):
        apply_table_operation(grid(BASE), payload)


def test_a_table_cannot_grow_without_end():
    wide = TableGrid(1, 500, ())
    tall = TableGrid(2000, 1, ())

    with pytest.raises(TableEditError, match="columns at most"):
        wide.insert_column(0)
    with pytest.raises(TableEditError, match="rows at most"):
        tall.insert_row(0)
