"""The grid of a table, and the corrections a reader makes to it (#461).

A table is `row_count` x `col_count` slots, and cells that each cover a
rectangle of them: one slot, or several when the cell is merged. Docling
tables may leave slots uncovered; an uncovered slot is an empty cell that
does not exist yet.

Every operation returns a new grid and leaves the one it was given alone.
Rows and columns are counted from 0.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

# A table read from a page is some tens of rows; a spreadsheet printed to PDF,
# some hundreds. The ceiling only stops a request from growing a table
# without end.
MAX_TABLE_ROWS = 2_000
MAX_TABLE_COLS = 500
MAX_CELL_TEXT_LENGTH = 100_000


class TableEditError(ValueError):
    """The correction does not fit the table."""


@dataclass(frozen=True)
class GridCell:
    row: int
    col: int
    row_span: int = 1
    col_span: int = 1
    text: str = ""
    column_header: bool = False
    row_header: bool = False
    row_section: bool = False
    # `(left, top, right, bottom)` on the page, when the cell was read from one.
    bbox: tuple[float, float, float, float] | None = None
    # Where the cell comes from, for the adapter that reads and writes the
    # table (a Docling cell); None for a cell an operation created.
    source: Any = None

    @property
    def row_end(self) -> int:
        """The first row under the cell."""
        return self.row + self.row_span

    @property
    def col_end(self) -> int:
        """The first column right of the cell."""
        return self.col + self.col_span

    def covers(self, row: int, col: int) -> bool:
        return self.row <= row < self.row_end and self.col <= col < self.col_end

    @property
    def is_merged(self) -> bool:
        return self.row_span > 1 or self.col_span > 1


@dataclass(frozen=True)
class TableGrid:
    row_count: int
    col_count: int
    cells: tuple[GridCell, ...] = ()

    def find_cell(self, row: int, col: int) -> GridCell | None:
        """The cell covering a slot, or None for a slot no cell covers."""
        return next((cell for cell in self.cells if cell.covers(row, col)), None)

    def _check_slot(self, row: int, col: int) -> None:
        if not (0 <= row < self.row_count and 0 <= col < self.col_count):
            raise TableEditError(
                f"The table has no cell at row {row + 1}, column {col + 1} "
                f"(it has {self.row_count} rows and {self.col_count} columns)"
            )

    def _sorted(self, cells: list[GridCell], row_count: int, col_count: int) -> TableGrid:
        """A grid with its cells in reading order: by row, then by column."""
        ordered = tuple(sorted(cells, key=lambda cell: (cell.row, cell.col)))
        return TableGrid(row_count, col_count, ordered)

    # --- content ---------------------------------------------------------

    def set_cell_text(self, row: int, col: int, text: str) -> TableGrid:
        """Replace the text of the cell covering a slot; an uncovered slot
        gets a cell of its own."""
        self._check_slot(row, col)
        if len(text) > MAX_CELL_TEXT_LENGTH:
            raise TableEditError("The text of a cell is too long")
        target = self.find_cell(row, col)
        if target is None:
            return self._sorted(
                [*self.cells, GridCell(row, col, text=text)], self.row_count, self.col_count
            )
        cells = [replace(cell, text=text) if cell is target else cell for cell in self.cells]
        return self._sorted(cells, self.row_count, self.col_count)

    # --- merged cells ----------------------------------------------------

    def merge_cells(self, row: int, col: int, row_span: int, col_span: int) -> TableGrid:
        """Make one cell of a rectangle of slots.

        The texts are joined in reading order; the merged cell keeps the
        header marks of its first cell. A cell that only partly lies in the
        rectangle would be cut in two: the merge is refused.
        """
        if row_span < 1 or col_span < 1 or row_span * col_span < 2:
            raise TableEditError("A merge takes at least two cells")
        self._check_slot(row, col)
        self._check_slot(row + row_span - 1, col + col_span - 1)
        row_end, col_end = row + row_span, col + col_span

        inside, outside = [], []
        for cell in self.cells:
            overlaps = (
                cell.row < row_end
                and cell.row_end > row
                and cell.col < col_end
                and cell.col_end > col
            )
            if not overlaps:
                outside.append(cell)
            elif (
                cell.row >= row
                and cell.row_end <= row_end
                and cell.col >= col
                and cell.col_end <= col_end
            ):
                inside.append(cell)
            else:
                raise TableEditError(
                    "The selection cuts through a merged cell: include it whole, or split it first"
                )
        inside.sort(key=lambda cell: (cell.row, cell.col))
        first = inside[0] if inside else GridCell(row, col)
        merged = replace(
            first,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
            text=" ".join(cell.text.strip() for cell in inside if cell.text.strip()),
            bbox=_unite_boxes([cell.bbox for cell in inside]),
            # The first cell's own source would bring its span back.
            source=first.source if first.row == row and first.col == col else None,
        )
        return self._sorted([*outside, merged], self.row_count, self.col_count)

    def split_cell(self, row: int, col: int) -> TableGrid:
        """Give back its single slots to a merged cell. The text stays in
        the first one; the others are empty and keep the header marks."""
        self._check_slot(row, col)
        target = self.find_cell(row, col)
        if target is None or not target.is_merged:
            raise TableEditError("This cell is not merged")
        pieces = [
            replace(
                target,
                row=r,
                col=c,
                row_span=1,
                col_span=1,
                text=target.text if (r, c) == (target.row, target.col) else "",
                # The box was that of the whole merged cell.
                bbox=None,
                source=target.source if (r, c) == (target.row, target.col) else None,
            )
            for r in range(target.row, target.row_end)
            for c in range(target.col, target.col_end)
        ]
        others = [cell for cell in self.cells if cell is not target]
        return self._sorted([*others, *pieces], self.row_count, self.col_count)

    # --- rows ------------------------------------------------------------

    def insert_row(self, index: int) -> TableGrid:
        """Add an empty row before `index` (`row_count` adds it at the end).

        A cell merged across the line the row is inserted on grows by one
        row instead of being cut. A table read without any cell (Docling
        found its place on the page, not its structure) has no column to
        put the row in: its first row brings its first column.
        """
        if not 0 <= index <= self.row_count:
            raise TableEditError(f"A row cannot be inserted at position {index + 1}")
        if self.row_count >= MAX_TABLE_ROWS:
            raise TableEditError(f"A table holds {MAX_TABLE_ROWS} rows at most")
        if self.col_count == 0:
            return TableGrid(self.row_count, 1, self.cells).insert_row(index)
        cells: list[GridCell] = []
        grown: set[int] = set()
        for cell in self.cells:
            if cell.row >= index:
                cells.append(replace(cell, row=cell.row + 1))
            elif cell.row_end > index:
                cells.append(replace(cell, row_span=cell.row_span + 1))
                grown.update(range(cell.col, cell.col_end))
            else:
                cells.append(cell)
        cells.extend(GridCell(index, col) for col in range(self.col_count) if col not in grown)
        return self._sorted(cells, self.row_count + 1, self.col_count)

    def delete_row(self, index: int) -> TableGrid:
        """Remove a row. A cell merged over it and others loses one row and
        keeps its text."""
        if not 0 <= index < self.row_count:
            raise TableEditError(f"The table has no row {index + 1}")
        if self.row_count == 1:
            raise TableEditError("The last row of a table cannot be deleted")
        cells: list[GridCell] = []
        for cell in self.cells:
            if cell.row_end <= index:
                cells.append(cell)
            elif cell.row > index:
                cells.append(replace(cell, row=cell.row - 1))
            elif cell.row_span > 1:
                cells.append(replace(cell, row_span=cell.row_span - 1, bbox=None))
        return self._sorted(cells, self.row_count - 1, self.col_count)

    def set_header_row(self, index: int, header: bool) -> TableGrid:
        """Mark, or unmark, every cell starting in a row as a column header."""
        if not 0 <= index < self.row_count:
            raise TableEditError(f"The table has no row {index + 1}")
        covered = {
            col
            for cell in self.cells
            if cell.row <= index < cell.row_end
            for col in range(cell.col, cell.col_end)
        }
        cells = [
            replace(cell, column_header=header) if cell.row == index else cell
            for cell in self.cells
        ]
        # Slots of the row no cell covers yet become header cells too.
        if header:
            cells.extend(
                GridCell(index, col, column_header=True)
                for col in range(self.col_count)
                if col not in covered
            )
        return self._sorted(cells, self.row_count, self.col_count)

    # --- columns ---------------------------------------------------------

    def insert_column(self, index: int) -> TableGrid:
        """Add an empty column before `index` (`col_count` adds it at the
        end). A cell merged across the line grows by one column. The first
        column of a table read without any cell brings its first row."""
        if not 0 <= index <= self.col_count:
            raise TableEditError(f"A column cannot be inserted at position {index + 1}")
        if self.col_count >= MAX_TABLE_COLS:
            raise TableEditError(f"A table holds {MAX_TABLE_COLS} columns at most")
        if self.row_count == 0:
            return TableGrid(1, self.col_count, self.cells).insert_column(index)
        cells: list[GridCell] = []
        grown: set[int] = set()
        for cell in self.cells:
            if cell.col >= index:
                cells.append(replace(cell, col=cell.col + 1))
            elif cell.col_end > index:
                cells.append(replace(cell, col_span=cell.col_span + 1))
                grown.update(range(cell.row, cell.row_end))
            else:
                cells.append(cell)
        # A new cell under a header row is a header too: the row stays whole.
        header_rows = {
            row
            for row in range(self.row_count)
            if any(cell.row == row and cell.column_header for cell in self.cells)
        }
        cells.extend(
            GridCell(row, index, column_header=row in header_rows)
            for row in range(self.row_count)
            if row not in grown
        )
        return self._sorted(cells, self.row_count, self.col_count + 1)

    def delete_column(self, index: int) -> TableGrid:
        """Remove a column. A cell merged over it and others loses one
        column and keeps its text."""
        if not 0 <= index < self.col_count:
            raise TableEditError(f"The table has no column {index + 1}")
        if self.col_count == 1:
            raise TableEditError("The last column of a table cannot be deleted")
        cells: list[GridCell] = []
        for cell in self.cells:
            if cell.col_end <= index:
                cells.append(cell)
            elif cell.col > index:
                cells.append(replace(cell, col=cell.col - 1))
            elif cell.col_span > 1:
                cells.append(replace(cell, col_span=cell.col_span - 1, bbox=None))
        return self._sorted(cells, self.row_count, self.col_count - 1)


def _unite_boxes(
    boxes: list[tuple[float, float, float, float] | None],
) -> tuple[float, float, float, float] | None:
    """The box around every given box; None as soon as one is unknown."""
    if not boxes or any(box is None for box in boxes):
        return None
    known = [box for box in boxes if box is not None]
    return (
        min(box[0] for box in known),
        min(box[1] for box in known),
        max(box[2] for box in known),
        max(box[3] for box in known),
    )


TABLE_OPERATIONS = frozenset(
    {
        "setCellText",
        "mergeCells",
        "splitCell",
        "insertRow",
        "deleteRow",
        "insertColumn",
        "deleteColumn",
        "setHeaderRow",
    }
)


def _read_index(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    # A bool is an int in Python: `True` must not pass for row 1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise TableEditError(f"editTable needs a whole number for `{key}`")
    return value


def apply_table_operation(grid: TableGrid, payload: dict[str, Any]) -> TableGrid:
    """Apply the operation an `editTable` command names to a grid.

    The payload is the command's: `operation`, with `row`, `col`, `rowSpan`,
    `colSpan`, `text` or `header` as that operation needs them.
    """
    operation = payload.get("operation")
    if operation == "setCellText":
        text = payload.get("text")
        if not isinstance(text, str):
            raise TableEditError("setCellText needs the text of the cell")
        return grid.set_cell_text(_read_index(payload, "row"), _read_index(payload, "col"), text)
    if operation == "mergeCells":
        return grid.merge_cells(
            _read_index(payload, "row"),
            _read_index(payload, "col"),
            _read_index(payload, "rowSpan"),
            _read_index(payload, "colSpan"),
        )
    if operation == "splitCell":
        return grid.split_cell(_read_index(payload, "row"), _read_index(payload, "col"))
    if operation == "insertRow":
        return grid.insert_row(_read_index(payload, "row"))
    if operation == "deleteRow":
        return grid.delete_row(_read_index(payload, "row"))
    if operation == "insertColumn":
        return grid.insert_column(_read_index(payload, "col"))
    if operation == "deleteColumn":
        return grid.delete_column(_read_index(payload, "col"))
    if operation == "setHeaderRow":
        header = payload.get("header")
        if not isinstance(header, bool):
            raise TableEditError("setHeaderRow needs `header` to be true or false")
        return grid.set_header_row(_read_index(payload, "row"), header)
    raise TableEditError(f"Unknown table operation: {operation}")
