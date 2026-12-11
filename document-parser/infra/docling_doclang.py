"""Docling adapter for the DocLang export."""

from __future__ import annotations

from docling_core.types.doc import DoclingDocument


class DoclingDocLangSerializer:
    """Render a serialized Docling document as DocLang XML."""

    def serialize(self, document_json: str) -> str:
        try:
            document = DoclingDocument.model_validate_json(document_json)
            # Same text `DoclingDocument.save_as_doclang` writes to disk.
            return f"{document.export_to_doclang()}\n"
        except Exception as exc:  # pydantic and serializer errors are implementation detail
            raise ValueError(f"Cannot export as DocLang: {exc}") from exc
