"""Analysis payloads on the local disk — the `ArtifactStore` port's adapter (#451).

The Markdown, HTML, pages, confidence scores, chunks and Docling document of
an analysis are files under `<root>/<analysis id>/`, one per kind, so the
`analysis_jobs` row stays a few hundred bytes. `analysis_artifacts` keeps,
for each, the `storage_uri` this store returned: a path relative to the root,
so moving the data directory with the database keeps every pointer valid.

The root defaults to an `artifacts` directory next to the database file
(`persistence.database.artifact_root`), read at each call: a test that points
`database.DB_PATH` at a temporary directory has its artifacts there too.
Pure standard library: persistence imports nothing from `infra`.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import shutil
import tempfile
from pathlib import Path

from domain.access_context import require_current_scope, safe_org_segment
from domain.value_objects import ARTIFACT_FORMATS, ArtifactKind, StoredArtifact
from persistence import database

logger = logging.getLogger(__name__)

_EXTENSIONS: dict[ArtifactKind, str] = {
    ArtifactKind.MARKDOWN: ".md",
    ArtifactKind.HTML: ".html",
    ArtifactKind.PAGES: ".json",
    ArtifactKind.CONFIDENCE: ".json",
    ArtifactKind.CANONICAL_DOCUMENT: ".json",
    ArtifactKind.CHUNKS: ".json",
}


class LocalFileArtifactStore:
    """Adapter for the `ArtifactStore` port, rooted at one directory."""

    def __init__(self, root: str | None = None) -> None:
        # None: follow `database.artifact_root()`, resolved at each call.
        self._root = root

    @property
    def root(self) -> Path:
        return Path(self._root if self._root is not None else database.artifact_root())

    def put(self, analysis_id: str, kind: ArtifactKind, content: str) -> StoredArtifact:
        org_id = require_current_scope().org_id
        kind = ArtifactKind(kind)
        data = content.encode("utf-8")
        org_segment = safe_org_segment(org_id)
        relative = f"{org_segment}/{_safe_segment(analysis_id)}/{kind.value}{_EXTENSIONS[kind]}"
        root = self.root.resolve()
        target = (root / relative).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"Refused to write an artifact outside {root}: {relative!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        # Written beside the target, then renamed over it: a reader never sees
        # half a payload, and a crash leaves the previous one in place.
        fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{kind.value}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as tmp:
                tmp.write(data)
            os.replace(tmp_name, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise
        return StoredArtifact(
            kind=kind,
            storage_uri=relative,
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
            canonical_format=ARTIFACT_FORMATS[kind],
        )

    def get(self, storage_uri: str) -> str | None:
        org_id = require_current_scope().org_id
        path = self._resolve(storage_uri, org_id=org_id)
        if path is None:
            return None
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            logger.warning("Artifact missing on disk: %s", path)
            return None

    def delete_analysis(self, analysis_id: str) -> None:
        org_id = require_current_scope().org_id
        try:
            segment = _safe_segment(analysis_id)
        except ValueError:
            logger.warning("Refused to delete artifacts of analysis id %r", analysis_id)
            return
        root = self.root.resolve()
        targets = [(root / safe_org_segment(org_id) / segment).resolve()]
        if org_id == "default":
            # Existing single-tenant rows stored flat `<root>/<analysis_id>/` before org namespacing.
            targets.append((root / segment).resolve())
        for directory in targets:
            if not directory.is_relative_to(root) or directory == root:
                logger.warning("Refused to delete artifacts outside %s: %s", root, directory)
                continue
            try:
                shutil.rmtree(directory)
            except FileNotFoundError:
                continue
            except OSError:
                logger.exception("Could not delete the artifacts of analysis %s", analysis_id)

    def _resolve(self, storage_uri: str, *, org_id: str) -> Path | None:
        """The file a `storage_uri` names, refused when outside root or another tenant."""
        root = self.root.resolve()
        path = (root / storage_uri).resolve()
        if not path.is_relative_to(root) or path == root:
            logger.warning("Refused to read an artifact outside %s: %s", root, storage_uri)
            return None
        org_root = (root / safe_org_segment(org_id)).resolve()
        in_org = (
            org_root.is_relative_to(root) and path.is_relative_to(org_root) and path != org_root
        )
        rel = path.relative_to(root)
        in_legacy_default = org_id == "default" and len(rel.parts) == 2
        if not (in_org or in_legacy_default):
            logger.warning(
                "Refused to read cross-tenant artifact for org %s: %s", org_id, storage_uri
            )
            return None
        return path


def _safe_segment(analysis_id: str) -> str:
    """`analysis_id` as one directory name; refuses anything that is not."""
    if not analysis_id or analysis_id in (".", "..") or "/" in analysis_id or "\\" in analysis_id:
        raise ValueError(f"Not a valid analysis id for an artifact path: {analysis_id!r}")
    return analysis_id
