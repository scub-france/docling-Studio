"""Tests for `LocalDocumentFileStore`, the `DocumentFileStore` adapter.

The delete guard is security-relevant: a stored path comes from the database,
and only a file inside the upload directory may ever be removed.
"""

from __future__ import annotations

import io
import logging
import os
from unittest.mock import patch

import pytest

from domain.access_context import (
    UnboundAccessScopeError,
    safe_org_segment,
    system_access_scope,
    unbind_access_scope,
)
from domain.ports import DocumentFileStore
from infra.document_file_store import LocalDocumentFileStore

_LOGGER = "infra.document_file_store"


def _logged(caplog) -> list[tuple[str, str]]:
    return [(r.levelname, r.getMessage()) for r in caplog.records if r.name == _LOGGER]


def test_adapter_satisfies_its_port(tmp_path):
    assert isinstance(LocalDocumentFileStore(str(tmp_path)), DocumentFileStore)


class TestSave:
    def test_writes_the_content_and_returns_its_absolute_path(self, tmp_path):
        uploads = tmp_path / "uploads"  # not created yet: `save` makes it
        content = b"%PDF-1.4 " + os.urandom(200 * 1024)  # several write chunks

        stored = LocalDocumentFileStore(str(uploads)).save("abc.pdf", io.BytesIO(content))

        assert stored == os.path.abspath(uploads / "default" / "abc.pdf")
        with open(stored, "rb") as f:
            assert f.read() == content

    def test_a_relative_upload_dir_still_gives_an_absolute_path(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)

        stored = LocalDocumentFileStore("uploads").save("abc.pdf", io.BytesIO(b"%PDF"))

        assert stored == str(tmp_path / "uploads" / "default" / "abc.pdf")

    def test_a_failed_copy_leaves_no_file(self, tmp_path):
        class Broken(io.BytesIO):
            def read(self, size=-1):
                data = super().read(4)
                if not data:
                    raise OSError("disk full")
                return data

        with pytest.raises(OSError, match="disk full"):
            LocalDocumentFileStore(str(tmp_path)).save("abc.pdf", Broken(b"%PDF-1.4"))

        assert [p for p in tmp_path.rglob("*") if p.is_file()] == []

    def test_namespaces_uploads_per_org_and_sanitizes_unsafe_org_ids(self, tmp_path):
        store = LocalDocumentFileStore(str(tmp_path))
        with system_access_scope(org_id="org-acme"):
            acme_path = store.save("doc.pdf", io.BytesIO(b"%PDF-acme"))
        with system_access_scope(org_id="../evil/org"):
            evil_path = store.save("doc.pdf", io.BytesIO(b"%PDF-evil"))

        evil_seg = safe_org_segment("../evil/org")
        assert acme_path == os.path.abspath(tmp_path / "org-acme" / "doc.pdf")
        assert evil_path == os.path.abspath(tmp_path / evil_seg / "doc.pdf")
        assert (tmp_path / "org-acme" / "doc.pdf").read_bytes() == b"%PDF-acme"
        assert (tmp_path / evil_seg / "doc.pdf").read_bytes() == b"%PDF-evil"

    @pytest.mark.parametrize("bad_name", ["", ".", "..", "../escape.pdf", "sub/a.pdf", r"a\b.pdf"])
    def test_refuses_traversal_file_names(self, tmp_path, bad_name):
        with pytest.raises(ValueError):
            LocalDocumentFileStore(str(tmp_path)).save(bad_name, io.BytesIO(b"%PDF"))


class TestDiscard:
    def test_removes_the_file(self, tmp_path):
        stored = tmp_path / "abc.pdf"
        stored.write_bytes(b"%PDF")

        LocalDocumentFileStore(str(tmp_path)).discard(str(stored))

        assert not stored.exists()

    def test_raises_when_it_cannot(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            LocalDocumentFileStore(str(tmp_path)).discard(str(tmp_path / "gone.pdf"))


class TestDeleteConfinement:
    @pytest.fixture
    def uploads(self, tmp_path):
        path = tmp_path / "uploads"
        path.mkdir()
        return path

    def test_deletes_a_file_inside_the_upload_dir(self, uploads, caplog):
        stored = uploads / "doc.pdf"
        stored.write_bytes(b"%PDF")

        with caplog.at_level(logging.INFO, logger=_LOGGER):
            LocalDocumentFileStore(str(uploads)).delete(str(stored))

        assert not stored.exists()
        assert _logged(caplog) == []

    def test_refuses_a_file_outside_the_upload_dir_and_logs_it(self, uploads, tmp_path, caplog):
        secret = tmp_path / "secret.txt"
        secret.write_bytes(b"secret")

        with caplog.at_level(logging.INFO, logger=_LOGGER):
            LocalDocumentFileStore(str(uploads)).delete(str(secret))

        assert secret.exists()
        assert _logged(caplog) == [
            ("WARNING", f"Refused to delete file outside upload dir: {secret}")
        ]

    def test_refuses_a_path_that_climbs_out_with_dot_dot(self, uploads, tmp_path, caplog):
        secret = tmp_path / "secret.txt"
        secret.write_bytes(b"secret")
        climbing = f"{uploads}{os.sep}..{os.sep}secret.txt"

        with caplog.at_level(logging.INFO, logger=_LOGGER):
            LocalDocumentFileStore(str(uploads)).delete(climbing)

        assert secret.exists()
        assert _logged(caplog) == [
            ("WARNING", f"Refused to delete file outside upload dir: {climbing}")
        ]

    def test_refuses_a_sibling_dir_sharing_the_prefix(self, uploads, tmp_path):
        sibling = tmp_path / "uploads-other"
        sibling.mkdir()
        victim = sibling / "doc.pdf"
        victim.write_bytes(b"%PDF")

        LocalDocumentFileStore(str(uploads)).delete(str(victim))

        assert victim.exists()

    def test_refuses_a_symlink_inside_that_points_outside(self, uploads, tmp_path, caplog):
        secret = tmp_path / "secret.txt"
        secret.write_bytes(b"secret")
        link = uploads / "doc.pdf"
        link.symlink_to(secret)

        with caplog.at_level(logging.INFO, logger=_LOGGER):
            LocalDocumentFileStore(str(uploads)).delete(str(link))

        assert secret.exists()
        assert link.is_symlink()
        assert _logged(caplog) == [
            ("WARNING", f"Refused to delete file outside upload dir: {link}")
        ]

    def test_a_missing_file_is_no_error(self, uploads, caplog):
        with caplog.at_level(logging.INFO, logger=_LOGGER):
            LocalDocumentFileStore(str(uploads)).delete(str(uploads / "gone.pdf"))

        assert _logged(caplog) == []

    def test_a_file_removed_meanwhile_is_logged_as_info(self, uploads, caplog):
        stored = uploads / "doc.pdf"
        stored.write_bytes(b"%PDF")

        with (
            caplog.at_level(logging.INFO, logger=_LOGGER),
            patch("infra.document_file_store.os.unlink", side_effect=FileNotFoundError),
        ):
            LocalDocumentFileStore(str(uploads)).delete(str(stored))

        assert _logged(caplog) == [("INFO", f"File already removed: {stored}")]

    def test_permission_denied_is_logged_as_an_error(self, uploads, caplog):
        stored = uploads / "doc.pdf"
        stored.write_bytes(b"%PDF")

        with (
            caplog.at_level(logging.INFO, logger=_LOGGER),
            patch("infra.document_file_store.os.unlink", side_effect=PermissionError),
        ):
            LocalDocumentFileStore(str(uploads)).delete(str(stored))

        assert stored.exists()
        assert _logged(caplog) == [("ERROR", f"Permission denied deleting file: {stored}")]

    def test_another_os_error_is_logged_as_a_warning(self, uploads, caplog):
        stored = uploads / "doc.pdf"
        stored.write_bytes(b"%PDF")

        with (
            caplog.at_level(logging.INFO, logger=_LOGGER),
            patch("infra.document_file_store.os.unlink", side_effect=OSError("busy")),
        ):
            LocalDocumentFileStore(str(uploads)).delete(str(stored))

        assert stored.exists()
        assert _logged(caplog) == [("WARNING", f"Could not delete file: {stored}")]


class TestHasFile:
    def test_a_regular_file(self, tmp_path):
        stored = tmp_path / "doc.pdf"
        stored.write_bytes(b"%PDF")

        assert LocalDocumentFileStore(str(tmp_path)).has_file(str(stored)) is True

    def test_a_missing_file_or_a_directory(self, tmp_path):
        store = LocalDocumentFileStore(str(tmp_path))

        assert store.has_file(str(tmp_path / "gone.pdf")) is False
        assert store.has_file(str(tmp_path)) is False


class TestResolve:
    def test_keeps_a_path_that_exists(self, tmp_path):
        uploads = tmp_path / "uploads"
        uploads.mkdir()
        stored = tmp_path / "elsewhere" / "doc.pdf"
        stored.parent.mkdir()
        stored.write_bytes(b"%PDF")

        assert LocalDocumentFileStore(str(uploads)).resolve(str(stored)) == str(stored)

    def test_resolves_docker_upload_path_from_local_worktree(self, tmp_path):
        local_file = tmp_path / "stored.pdf"
        local_file.write_bytes(b"%PDF-1.4")

        resolved = LocalDocumentFileStore(str(tmp_path)).resolve("/app/uploads/stored.pdf")

        assert resolved == str(local_file.resolve())

    def test_keeps_the_original_path_when_neither_exists(self, tmp_path):
        resolved = LocalDocumentFileStore(str(tmp_path)).resolve("/app/uploads/gone.pdf")

        assert resolved == "/app/uploads/gone.pdf"


class TestReadFingerprint:
    def test_size_and_modification_time(self, tmp_path):
        stored = tmp_path / "doc.pdf"
        stored.write_bytes(b"%PDF-1.4")

        size, mtime_ns = LocalDocumentFileStore(str(tmp_path)).read_fingerprint(str(stored))

        assert (size, mtime_ns) == (8, stored.stat().st_mtime_ns)

    def test_a_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            LocalDocumentFileStore(str(tmp_path)).read_fingerprint(str(tmp_path / "gone.pdf"))


class TestOrgIsolationAndFailClosed:
    def test_safe_org_segment_allowlist_and_deterministic_fallback(self):
        assert safe_org_segment("default") == "default"
        assert safe_org_segment("org-acme_1.2") == "org-acme_1.2"
        assert safe_org_segment("a" * 64) == "a" * 64

        for unsafe in ("", ".", "..", "../escape", "org/a", r"org\a", "org a", "a" * 65, "org\x00"):
            seg = safe_org_segment(unsafe)
            assert seg.startswith("org_")
            assert len(seg) == 36
            assert seg == safe_org_segment(unsafe)

    def test_legacy_flat_fallback_allowed_only_for_default_org(self, tmp_path):
        legacy_file = tmp_path / "legacy.pdf"
        legacy_file.write_bytes(b"%PDF-legacy")
        store = LocalDocumentFileStore(str(tmp_path))

        with system_access_scope(org_id="default"):
            assert store.resolve("/app/uploads/legacy.pdf") == str(legacy_file.resolve())
            assert store.resolve(str(legacy_file)) == str(legacy_file)
        with system_access_scope(org_id="org-beta"):
            assert store.resolve("/app/uploads/legacy.pdf") == "/app/uploads/legacy.pdf"
            denied = store.resolve(str(legacy_file))
            assert not os.path.exists(denied)
            assert str(tmp_path / "org-beta") in denied

    def test_resolve_and_compute_sha256_refuse_cross_org_upload_paths(self, tmp_path):
        store = LocalDocumentFileStore(str(tmp_path))
        with system_access_scope(org_id="org-acme"):
            acme_path = store.save("report.pdf", io.BytesIO(b"%PDF-acme"))
            assert store.resolve(acme_path) == acme_path
            assert store.resolve("/app/uploads/org-acme/report.pdf") == str(
                (tmp_path / "org-acme" / "report.pdf").resolve()
            )
            assert store.compute_sha256(acme_path)

        with system_access_scope(org_id="org-beta"):
            # Docker fallback cannot reach org-acme
            assert store.resolve("/app/uploads/org-acme/report.pdf") == (
                "/app/uploads/org-acme/report.pdf"
            )
            # Direct path into org-acme inside upload_dir fails closed to a non-existent path
            denied = store.resolve(acme_path)
            assert not os.path.exists(denied)
            assert str((tmp_path / "org-beta").resolve()) in denied
            with pytest.raises(FileNotFoundError):
                store.compute_sha256(acme_path)

    def test_delete_refuses_other_org_files_and_legacy_flat_files_for_non_default(self, tmp_path):
        store = LocalDocumentFileStore(str(tmp_path))
        with system_access_scope(org_id="org-acme"):
            acme_path = store.save("secret.pdf", io.BytesIO(b"%PDF-acme"))
        legacy_path = tmp_path / "legacy.pdf"
        legacy_path.write_bytes(b"%PDF-legacy")

        with system_access_scope(org_id="org-beta"):
            store.delete(acme_path)
            store.delete(str(legacy_path))
        with system_access_scope(org_id="default"):
            store.delete(acme_path)

        assert os.path.isfile(acme_path)
        assert legacy_path.is_file()

        with system_access_scope(org_id="org-acme"):
            store.delete(acme_path)
        with system_access_scope(org_id="default"):
            store.delete(str(legacy_path))
        assert not os.path.exists(acme_path)
        assert not legacy_path.exists()

    def test_unbound_scope_fails_closed(self, tmp_path):
        store = LocalDocumentFileStore(str(tmp_path))
        with system_access_scope(org_id="org-acme"):
            acme_path = store.save("secret.pdf", io.BytesIO(b"%PDF-acme"))

        with unbind_access_scope():
            with pytest.raises(UnboundAccessScopeError):
                store.save("other.pdf", io.BytesIO(b"%PDF"))
            with pytest.raises(UnboundAccessScopeError):
                store.delete(acme_path)
            with pytest.raises(UnboundAccessScopeError):
                store.resolve(acme_path)
            with pytest.raises(UnboundAccessScopeError):
                store.compute_sha256(acme_path)
        assert os.path.isfile(acme_path)
