"""Read and write the grid of a Docling table (#461).

The rules of a table correction live in `domain/table_grid.py`, on plain
cells. This module is the only place that knows a Docling `TableCell`: it
turns the cells of a `TableItem` into a grid, and a corrected grid back into
cells, keeping what a correction does not touch (the box of a cell, its
`fillable` mark, a rich cell's reference).
"""

from __future__ import annotations

from typing import Any

from docling_core.types.doc import BoundingBox, TableCell, TableItem

from domain.table_grid import GridCell, TableGrid


def _read_box(cell: Any) -> tuple[float, float, float, float] | None:
    """The box of a cell as `(left, low, right, high)`, whatever its origin:
    the union of two such boxes is then the same arithmetic either way."""
    bbox = getattr(cell, "bbox", None)
    if bbox is None:
        return None
    return (bbox.l, min(bbox.t, bbox.b), bbox.r, max(bbox.t, bbox.b))


def read_grid(table: TableItem) -> TableGrid:
    """The grid of a Docling table. A cell keeps the Docling cell it came
    from as its `source`."""
    data = table.data
    cells = []
    for cell in data.table_cells:
        row, col = cell.start_row_offset_idx, cell.start_col_offset_idx
        cells.append(
            GridCell(
                row=row,
                col=col,
                # The offsets are what Docling lays the grid out with.
                row_span=max(1, cell.end_row_offset_idx - row),
                col_span=max(1, cell.end_col_offset_idx - col),
                text=cell.text,
                column_header=cell.column_header,
                row_header=cell.row_header,
                row_section=cell.row_section,
                bbox=_read_box(cell),
                source=cell,
            )
        )
    ordered = tuple(sorted(cells, key=lambda cell: (cell.row, cell.col)))
    return TableGrid(data.num_rows, data.num_cols, ordered)


def _write_box(cell: GridCell, origin: Any) -> BoundingBox | None:
    """The Docling box of a grid cell: the one it had when nothing moved it,
    a new one around the cells a merge joined, none when it is unknown."""
    if cell.bbox is None:
        return None
    source_box = getattr(cell.source, "bbox", None)
    if source_box is not None and _read_box(cell.source) == cell.bbox:
        return source_box
    left, low, right, high = cell.bbox
    top_down = getattr(origin, "value", origin) == "TOPLEFT"
    return BoundingBox(
        l=left,
        t=low if top_down else high,
        r=right,
        b=high if top_down else low,
        coord_origin=origin,
    )


def write_grid(table: TableItem, grid: TableGrid) -> None:
    """Replace the cells of a Docling table with those of a corrected grid."""
    boxes = [cell.bbox for cell in table.data.table_cells if cell.bbox is not None]
    origin = boxes[0].coord_origin if boxes else None
    cells: list[TableCell] = []
    for cell in grid.cells:
        placed = {
            "start_row_offset_idx": cell.row,
            "end_row_offset_idx": cell.row_end,
            "start_col_offset_idx": cell.col,
            "end_col_offset_idx": cell.col_end,
            "row_span": cell.row_span,
            "col_span": cell.col_span,
            "column_header": cell.column_header,
            "row_header": cell.row_header,
            "row_section": cell.row_section,
            "bbox": _write_box(cell, origin) if origin is not None else None,
        }
        source = cell.source
        if isinstance(source, TableCell) and (
            type(source) is TableCell or source.text == cell.text
        ):
            cells.append(source.model_copy(update={**placed, "text": cell.text}))
        else:
            # A cell an operation created, or a rich cell whose text was
            # typed over: it now holds plain text, not a reference.
            fillable = bool(getattr(source, "fillable", False))
            cells.append(TableCell(text=cell.text, fillable=fillable, **placed))
    # A copy of the data it had: whatever else it carries (its orientation,
    # in the versions of docling-core that have one) is kept.
    table.data = table.data.model_copy(
        update={"table_cells": cells, "num_rows": grid.row_count, "num_cols": grid.col_count}
    )
