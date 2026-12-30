"""Which saved table corrections depend on which (#461).

A table correction names its cells by row and column, as the table stood when
it was saved. Reverting an inserted row, or reapplying it, moves the cells
under it: a later correction would then replay, without failing, on another
cell than the one the reader corrected. These rules find such corrections, so
that the change of history is refused instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from domain.analysis_editing import AnalysisEditError

if TYPE_CHECKING:
    from domain.analysis_editing import EditCommand, StoredEditCommand

_ROW_SHIFTS = frozenset({"insertRow", "deleteRow"})
_COLUMN_SHIFTS = frozenset({"insertColumn", "deleteColumn"})
_SHIFTS = _ROW_SHIFTS | _COLUMN_SHIFTS
# Merging or splitting moves no cell, but changes which one covers a slot.
_SHAPE_OPERATIONS = _SHIFTS | {"mergeCells", "splitCell"}


def check_table_edit_order(stored: list[StoredEditCommand], change: EditCommand) -> None:
    """Refuse a `setCommandActive` that sends a table correction to another cell.

    Corrections already misplaced before the change do not block it: history
    saved before this rule can still be put right.
    """
    target, enabled = change.payload["targetSequence"], change.payload["active"]
    records = {record.sequence: record.command for record in stored}
    states, made_on = _read_states(stored)
    before = _find_misplaced(records, states, made_on)
    after = _find_misplaced(records, {**states, target: enabled}, made_on)
    for sequence, shape in sorted(after.items()):
        if sequence in before:
            continue
        verb = "without" if shape not in made_on[sequence] else "after"
        raise AnalysisEditError(
            f"edit #{sequence} corrects the same table and was made {verb} edit #{shape}, "
            "so it would land on another cell"
        )


def _read_states(
    stored: list[StoredEditCommand],
) -> tuple[dict[int, bool], dict[int, frozenset[int]]]:
    """The state of each saved edit, and for each table correction the shape
    corrections of its table that were active when it was saved."""
    states: dict[int, bool] = {}
    made_on: dict[int, frozenset[int]] = {}
    shapes: dict[str, set[int]] = {}
    for record in stored:
        payload = record.command.payload
        if record.command.command_type == "setCommandActive":
            states[payload["targetSequence"]] = payload["active"]
            continue
        if record.command.command_type == "editTable":
            of_table = shapes.setdefault(str(payload.get("elementId")), set())
            made_on[record.sequence] = frozenset(item for item in of_table if states[item])
            if payload.get("operation") in _SHAPE_OPERATIONS:
                of_table.add(record.sequence)
        states[record.sequence] = True
    return states, made_on


def _find_misplaced(
    records: dict[int, EditCommand],
    states: dict[int, bool],
    made_on: dict[int, frozenset[int]],
) -> dict[int, int]:
    """The active corrections that no longer replay on the cells they were
    made on, each with a shape correction that explains it."""
    misplaced: dict[int, int] = {}
    for sequence, then in made_on.items():
        if not states[sequence]:
            continue
        payload = records[sequence].payload
        now = {
            earlier
            for earlier in made_on
            if earlier < sequence
            and states[earlier]
            and records[earlier].payload.get("elementId") == payload.get("elementId")
            and records[earlier].payload.get("operation") in _SHAPE_OPERATIONS
        }
        # Rows and columns compare only while nothing in between moved them.
        shifts = {
            earlier
            for earlier in then | now
            if records[earlier].payload.get("operation") in _SHIFTS
        }
        for shape in sorted(then ^ now):
            moved_since = any(shift > shape for shift in shifts)
            if moved_since or _reaches(records[shape].payload, payload):
                misplaced[sequence] = shape
                break
    return misplaced


def _reaches(shape: dict[str, Any], correction: dict[str, Any]) -> bool:
    """Whether a shape correction changes which cells `correction` names."""
    operation = shape["operation"]
    last_row = _read_end(correction, "row", "rowSpan")
    last_col = _read_end(correction, "col", "colSpan")
    if operation in _ROW_SHIFTS:
        return last_row is not None and last_row >= shape["row"]
    if operation in _COLUMN_SHIFTS:
        return last_col is not None and last_col >= shape["col"]
    # A merge or a split matters to a text typed in one of its cells. A split
    # does not say how far its cell went: any slot right of or below counts.
    if correction.get("operation") != "setCellText" or last_row is None or last_col is None:
        return False
    if last_row < shape["row"] or last_col < shape["col"]:
        return False
    return operation == "splitCell" or (
        last_row < shape["row"] + shape["rowSpan"] and last_col < shape["col"] + shape["colSpan"]
    )


def _read_end(correction: dict[str, Any], key: str, span: str) -> int | None:
    """The last row (or column) a correction names; None when it names none."""
    first = correction.get(key)
    if first is None:
        return None
    return first + (correction.get(span) or 1) - 1
