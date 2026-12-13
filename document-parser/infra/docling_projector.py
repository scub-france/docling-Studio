"""Canonical projection of an edited DoclingDocument."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from docling_core.types.doc import DoclingDocument, SectionHeaderItem, TableItem, TextItem

from domain.analysis_editing import (
    MERGEABLE_TEXT_LABELS,
    EditorElement,
    EditorProvenance,
    EditorTable,
    EditorTableCell,
    EditorTreeNode,
    ProjectedAnalysis,
)
from domain.heading_tree import nest_by_heading
from domain.value_objects import DEFAULT_PAGE_HEIGHT
from infra.bbox import to_topleft_list
from infra.docling_pages import extract_pages_detail
from infra.docling_tables import read_grid


class DoclingAnalysisProjector:
    """Build all frontend projections from one validated Docling model."""

    def project(
        self,
        document: Any,
        *,
        base_analysis_id: str,
        logical_ids: dict[str, str],
    ) -> ProjectedAnalysis:
        items_with_levels = list(document.iterate_items(with_groups=True, traverse_pictures=True))
        by_ref = {
            item.self_ref: item for item, _ in items_with_levels if getattr(item, "self_ref", None)
        }
        object_to_id = self._map_objects_to_ids(items_with_levels, logical_ids)
        editor_elements = tuple(
            self._build_editor_element(item, level, object_to_id, document)
            for item, level in items_with_levels
            if getattr(item, "self_ref", None)
        )
        # Same page mapping as a fresh conversion (#396): the workspace shows
        # this projection by default, so element types must match the parser's.
        pages, _ = extract_pages_detail(document)
        tree = self._build_tree(document, by_ref, object_to_id)
        model = {
            "baseAnalysisId": base_analysis_id,
            "elements": [self._to_element_dict(element) for element in editor_elements],
            # The outline too, so that a stored working copy is read back
            # without parsing or projecting its document again.
            "tree": [self._to_tree_dict(node) for node in tree],
        }
        # Serialized before the exports, which render the edited text through
        # `orig` for a moment: the canonical JSON keeps the original OCR text.
        document_json = document.model_dump_json()
        content_markdown, content_html = self._export(document)
        return ProjectedAnalysis(
            document_json=document_json,
            content_markdown=content_markdown,
            content_html=content_html,
            pages_json=json.dumps([asdict(page) for page in pages]),
            editor_model_json=json.dumps(model),
            tree=tree,
            elements=editor_elements,
        )

    @staticmethod
    def _map_objects_to_ids(
        items_with_levels: list[tuple[Any, int]], logical_ids: dict[str, str]
    ) -> dict[int, str]:
        ref_to_id = {ref: logical for logical, ref in logical_ids.items()}
        return {
            id(item): ref_to_id[item.self_ref]
            for item, _ in items_with_levels
            if getattr(item, "self_ref", None) in ref_to_id
        }

    @staticmethod
    def _export(document: Any) -> tuple[str, str]:
        """The Markdown and HTML of `document`, with the user's edited text.

        Docling's exporters prefer `orig` as OCR evidence. `orig` stays
        immutable in document_json, so each edited text item renders its
        `text` through `orig` only while exporting, in place rather than on a
        deep copy of the whole document, and gets its `orig` back after.
        """
        swapped: list[tuple[TextItem, str]] = []
        try:
            for item in document.texts:
                if isinstance(item, TextItem) and item.orig != item.text:
                    swapped.append((item, item.orig))
                    item.orig = item.text
            return document.export_to_markdown(), document.export_to_html()
        finally:
            for item, orig in swapped:
                item.orig = orig

    def project_serialized(
        self,
        document_json: str,
        *,
        base_analysis_id: str,
        editor_model_json: str,
        content_markdown: str | None = None,
        content_html: str | None = None,
        pages_json: str | None = None,
    ) -> ProjectedAnalysis:
        """Project a validated working copy without replaying its commands.

        A working copy whose editor model carries the outline, given with its
        stored Markdown, HTML and pages, is read back as is: no Docling
        parsing, copy or export. One stored before the outline was is
        projected again from its document.
        """
        model = json.loads(editor_model_json)
        if (
            "tree" in model
            and content_markdown is not None
            and content_html is not None
            and pages_json is not None
        ):
            return self._restore(
                model,
                document_json=document_json,
                base_analysis_id=base_analysis_id,
                editor_model_json=editor_model_json,
                content_markdown=content_markdown,
                content_html=content_html,
                pages_json=pages_json,
            )
        document = DoclingDocument.model_validate_json(document_json)
        logical_ids = {element["id"]: element["selfRef"] for element in model.get("elements", [])}
        return self.project(
            document,
            base_analysis_id=base_analysis_id,
            logical_ids=logical_ids,
        )

    @classmethod
    def _restore(
        cls,
        model: dict[str, Any],
        *,
        document_json: str,
        base_analysis_id: str,
        editor_model_json: str,
        content_markdown: str,
        content_html: str,
        pages_json: str,
    ) -> ProjectedAnalysis:
        """The projection a working copy stored, decoded from its editor model."""
        if model.get("baseAnalysisId") != base_analysis_id:
            raise ValueError("The working copy belongs to another analysis")
        return ProjectedAnalysis(
            document_json=document_json,
            content_markdown=content_markdown,
            content_html=content_html,
            pages_json=pages_json,
            editor_model_json=editor_model_json,
            tree=tuple(cls._from_tree_dict(node) for node in model["tree"]),
            elements=tuple(cls._from_element_dict(element) for element in model["elements"]),
        )

    @staticmethod
    def _get_label(item: Any) -> str:
        value = getattr(item, "label", "text")
        return str(getattr(value, "value", value)).lower()

    @classmethod
    def _read_heading_level(cls, item: Any) -> int | None:
        """Section headers by class and the title by label; a title has no
        `level`, so it is 0 and contains the sections after it."""
        if not isinstance(item, SectionHeaderItem) and cls._get_label(item) != "title":
            return None
        return int(getattr(item, "level", 0) or 0)

    def _build_editor_element(
        self,
        item: Any,
        level: int,
        object_to_id: dict[int, str],
        document: Any,
    ) -> EditorElement:
        label = self._get_label(item)
        parent = item.parent.resolve(doc=document) if getattr(item, "parent", None) else None
        parent_id = object_to_id.get(id(parent)) if parent is not None else None
        children = self._read_child_ids(item, object_to_id, document)
        text = getattr(item, "text", None)
        if isinstance(item, TableItem):
            text = item.export_to_markdown()
        provenance = self._build_provenance(item, document)
        # `editable` is about the text of the element: a table is corrected
        # through its grid (#461), with `editTable`.
        editable = isinstance(item, TextItem)
        operations = self._list_supported_operations(item, label)
        reason = (
            None
            if editable or isinstance(item, TableItem)
            else f"{label.replace('_', ' ').capitalize()} elements are not editable yet."
        )
        return EditorElement(
            id=object_to_id[id(item)],
            self_ref=item.self_ref,
            parent_id=parent_id,
            type=label,
            text=text,
            heading_level=getattr(item, "level", None),
            children=children,
            provenance=provenance,
            editable=editable,
            supported_operations=operations,  # type: ignore[arg-type]
            non_editable_reason=reason,
            table=self._build_table(item, document) if isinstance(item, TableItem) else None,
        )

    @staticmethod
    def _build_table(item: TableItem, document: Any) -> EditorTable:
        """The grid of a table, each cell with its box on the table's page."""
        page_no = int(item.prov[0].page_no) if item.prov else None
        page_height = float(
            document.pages[page_no].size.height
            if page_no is not None and page_no in document.pages
            else DEFAULT_PAGE_HEIGHT
        )
        grid = read_grid(item)
        cells = []
        for cell in grid.cells:
            source_box = getattr(cell.source, "bbox", None)
            box = to_topleft_list(source_box, page_height) if source_box is not None else None
            cells.append(
                EditorTableCell(
                    row=cell.row,
                    col=cell.col,
                    row_span=cell.row_span,
                    col_span=cell.col_span,
                    text=cell.text,
                    column_header=cell.column_header,
                    row_header=cell.row_header,
                    # A degenerate box says nothing about where the cell is.
                    bbox=tuple(box) if box and box[2] > box[0] and box[3] > box[1] else None,
                )
            )
        return EditorTable(grid.row_count, grid.col_count, tuple(cells))

    @staticmethod
    def _read_child_ids(item: Any, object_to_id: dict[int, str], document: Any) -> tuple[str, ...]:
        return tuple(
            object_to_id[id(ref.resolve(document))]
            for ref in getattr(item, "children", [])
            if id(ref.resolve(doc=document)) in object_to_id
        )

    @staticmethod
    def _build_provenance(item: Any, document: Any) -> tuple[EditorProvenance, ...]:
        return tuple(
            EditorProvenance(
                page=int(prov.page_no),
                bbox=tuple(
                    to_topleft_list(
                        prov.bbox,
                        float(
                            document.pages[int(prov.page_no)].size.height
                            if int(prov.page_no) in document.pages
                            else DEFAULT_PAGE_HEIGHT
                        ),
                    )
                ),
            )
            for prov in getattr(item, "prov", [])
        )

    @staticmethod
    def _list_supported_operations(item: Any, label: str) -> tuple[str, ...]:
        if isinstance(item, TableItem):
            return ("editTable",)
        editable = isinstance(item, TextItem)
        operations: tuple[str, ...] = ("replaceText", "deleteElement") if editable else ()
        if isinstance(item, SectionHeaderItem):
            operations = ("replaceText", "setHeadingLevel", "deleteElement")
        if label in MERGEABLE_TEXT_LABELS and editable:
            operations = (
                "replaceText",
                "mergeText",
                "moveElement",
                "deleteElement",
                "deleteElements",
            )
        return operations

    def _build_tree(
        self,
        document: Any,
        by_ref: dict[str, Any],
        object_to_id: dict[int, str],
    ) -> tuple[EditorTreeNode, ...]:
        # Docling keeps ordinary body items in reading order and stores
        # heading levels as metadata.  Build the semantic outline here so
        # the editor tree reflects the same hierarchy users see in Markdown.
        top_level = [
            child
            for child_ref in document.body.children
            if (child := by_ref.get(child_ref.cref)) is not None and id(child) in object_to_id
        ]
        roots: list[dict[str, Any]] = []
        placed: list[dict[str, Any]] = []
        for step in nest_by_heading(top_level, level_of=self._read_heading_level).steps:
            node = self._build_tree_node(top_level[step.position], document, object_to_id)
            entry = {"node": node, "children": []}
            siblings = roots if step.parent is None else placed[step.parent]["children"]
            siblings.append(entry)
            placed.append(entry)
        return self._freeze_tree(roots)

    def _build_tree_node(
        self, item: Any, document: Any, object_to_id: dict[int, str]
    ) -> EditorTreeNode:
        label = self._get_label(item)
        text = getattr(item, "text", None) or getattr(item, "name", None) or label
        children = tuple(
            self._build_tree_node(child, document, object_to_id)
            for child_ref in getattr(item, "children", [])
            if (child := child_ref.resolve(doc=document)) is not None
        )
        return EditorTreeNode(object_to_id[id(item)], label, str(text), children)

    @classmethod
    def _freeze_tree(cls, entries: list[dict[str, Any]]) -> tuple[EditorTreeNode, ...]:
        return tuple(
            EditorTreeNode(
                element_id=entry["node"].element_id,
                type=entry["node"].type,
                label=entry["node"].label,
                children=cls._freeze_tree(entry["children"]) or entry["node"].children,
            )
            for entry in entries
        )

    @staticmethod
    def _to_element_dict(element: EditorElement) -> dict[str, Any]:
        return {
            "id": element.id,
            "selfRef": element.self_ref,
            "parentId": element.parent_id,
            "type": element.type,
            "text": element.text,
            "headingLevel": element.heading_level,
            "children": list(element.children),
            "provenance": [{"page": p.page, "bbox": list(p.bbox)} for p in element.provenance],
            "editable": element.editable,
            "supportedOperations": list(element.supported_operations),
            "nonEditableReason": element.non_editable_reason,
            "table": (
                {
                    "rowCount": element.table.row_count,
                    "colCount": element.table.col_count,
                    "cells": [
                        {
                            "row": cell.row,
                            "col": cell.col,
                            "rowSpan": cell.row_span,
                            "colSpan": cell.col_span,
                            "text": cell.text,
                            "columnHeader": cell.column_header,
                            "rowHeader": cell.row_header,
                            "bbox": list(cell.bbox) if cell.bbox else None,
                        }
                        for cell in element.table.cells
                    ],
                }
                if element.table
                else None
            ),
        }

    @classmethod
    def _to_tree_dict(cls, node: EditorTreeNode) -> dict[str, Any]:
        return {
            "elementId": node.element_id,
            "type": node.type,
            "label": node.label,
            "children": [cls._to_tree_dict(child) for child in node.children],
        }

    @classmethod
    def _from_tree_dict(cls, node: dict[str, Any]) -> EditorTreeNode:
        return EditorTreeNode(
            element_id=node["elementId"],
            type=node["type"],
            label=node["label"],
            children=tuple(cls._from_tree_dict(child) for child in node["children"]),
        )

    @staticmethod
    def _from_element_dict(element: dict[str, Any]) -> EditorElement:
        """The inverse of `_to_element_dict`."""
        table = element["table"]
        return EditorElement(
            id=element["id"],
            self_ref=element["selfRef"],
            parent_id=element["parentId"],
            type=element["type"],
            text=element["text"],
            heading_level=element["headingLevel"],
            children=tuple(element["children"]),
            provenance=tuple(
                EditorProvenance(page=p["page"], bbox=tuple(p["bbox"]))
                for p in element["provenance"]
            ),
            editable=element["editable"],
            supported_operations=tuple(element["supportedOperations"]),
            non_editable_reason=element["nonEditableReason"],
            table=(
                EditorTable(
                    row_count=table["rowCount"],
                    col_count=table["colCount"],
                    cells=tuple(
                        EditorTableCell(
                            row=cell["row"],
                            col=cell["col"],
                            row_span=cell["rowSpan"],
                            col_span=cell["colSpan"],
                            text=cell["text"],
                            column_header=cell["columnHeader"],
                            row_header=cell["rowHeader"],
                            bbox=tuple(cell["bbox"]) if cell["bbox"] else None,
                        )
                        for cell in table["cells"]
                    ),
                )
                if table
                else None
            ),
        )
