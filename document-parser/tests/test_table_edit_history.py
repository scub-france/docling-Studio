"""Which changes of the saved history would move a table correction (#461)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from domain.analysis_editing import AnalysisEditError, EditCommand, StoredEditCommand
from domain.table_edit_history import check_table_edit_order

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _edit(operation: str, table: str = "t", **fields) -> EditCommand:
    return EditCommand("editTable", {"elementId": table, "operation": operation, **fields})


def _set(sequence: int, active: bool) -> EditCommand:
    return EditCommand("setCommandActive", {"targetSequence": sequence, "active": active})


def _check(commands: list[EditCommand], change: EditCommand) -> None:
    stored = [
        StoredEditCommand(f"id-{sequence}", "an-1", sequence, command, "", _NOW)
        for sequence, command in enumerate(commands, start=1)
    ]
    check_table_edit_order(stored, change)


_TEXT = _edit("setCellText", row=3, col=2, text="x")


@pytest.mark.parametrize(
    "shape",
    [
        _edit("insertRow", row=3),
        _edit("deleteRow", row=0),
        _edit("insertColumn", col=1),
        _edit("deleteColumn", col=2),
        _edit("mergeCells", row=2, col=2, rowSpan=2, colSpan=1),
        _edit("splitCell", row=3, col=1),
    ],
)
def test_a_shape_correction_a_later_text_relies_on_cannot_be_reverted(shape):
    with pytest.raises(AnalysisEditError, match=r"edit #2 .* after edit #1"):
        _check([shape, _TEXT], _set(1, False))


@pytest.mark.parametrize(
    ("shape", "later"),
    [
        (_edit("insertRow", row=4), _TEXT),
        (_edit("insertColumn", col=3), _TEXT),
        (_edit("mergeCells", row=0, col=0, rowSpan=2, colSpan=2), _TEXT),
        (_edit("splitCell", row=4, col=0), _TEXT),
        # Rows do not move the columns, and a merge moves nothing.
        (_edit("insertRow", row=0), _edit("deleteColumn", col=1)),
        (_edit("mergeCells", row=0, col=0, rowSpan=1, colSpan=2), _edit("deleteRow", row=2)),
        # Another table, or no table at all.
        (_edit("insertRow", row=0), _edit("setCellText", "other", row=3, col=2, text="x")),
        (_edit("insertRow", row=0), EditCommand("replaceText", {"elementId": "p", "text": "x"})),
        # Correcting a text again needs no other text.
        (_edit("setCellText", row=3, col=2, text="y"), _TEXT),
    ],
)
def test_a_correction_nothing_later_relies_on_can_be_reverted(shape, later):
    _check([shape, later], _set(1, False))


def test_the_last_correction_can_always_be_reverted():
    _check([_edit("insertRow", row=0), _TEXT], _set(2, False))


def test_positions_are_not_compared_across_another_shift():
    commands = [_edit("insertRow", row=4), _edit("deleteRow", row=0), _TEXT]
    with pytest.raises(AnalysisEditError, match="edit #3"):
        _check(commands, _set(1, False))


def test_a_history_already_misplaced_can_be_put_right():
    # Reverted under the text by an earlier version: reapplying repairs it,
    # and an unrelated edit still toggles.
    commands = [
        _edit("insertRow", row=0),
        _TEXT,
        _edit("setCellText", row=0, col=0, text="y"),
        _set(1, False),
    ]
    _check(commands, _set(1, True))
    _check(commands, _set(2, False))
    _check([*commands, EditCommand("replaceText", {"elementId": "p", "text": "x"})], _set(5, False))
