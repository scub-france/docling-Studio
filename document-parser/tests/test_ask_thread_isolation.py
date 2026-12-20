"""Per-user Ask thread isolation and reader-level thread clear tests.

Verifies:
1. Repository-level isolation (`SqliteAskThreadRepository`): two users in the
   same organization get distinct thread IDs on the same analysis, read only
   their own messages (`list_messages` and `list_recent`), cannot `append` into
   another user's `thread_id`, and `clear` deletes strictly the caller's thread.
2. Full `create_app` (`AUTH_MODE=fake-oidc`) E2E flow: Alice (`admin`/`editor`
   in `org-alpha`) and Bob (`viewer` in `org-alpha`) both ask questions against
   the same analysis, see only their own 2 messages on `GET .../ask/thread`,
   and Bob (`document:read` only) can `DELETE .../ask/thread` (204), clearing
   only Bob's thread while leaving Alice's 2 messages intact.
3. `AUTH_MODE=disabled` continues to open, read, and clear Ask threads cleanly.
"""

from __future__ import annotations

import dataclasses
import io
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pypdfium2 as pdfium
import pytest
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size
from fastapi.testclient import TestClient

import bootstrap.factories as factories_module
import persistence.database as db_module
from domain.access_context import bind_access_scope
from domain.ask import AskMessage, Ranking
from domain.authorization import VIEWER_PERMISSIONS, AccessScope
from domain.models import AnalysisJob, Document
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.settings import Settings
from main import create_app
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.ask_thread_repo import SqliteAskThreadRepository
from persistence.document_repo import SqliteDocumentRepository
from services.ask_service import AskService

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI


ALICE_SCOPE = AccessScope(
    org_id="org-alpha",
    user_id="user-alice",
    subject_key="fake-oidc:user-alice",
    permissions=VIEWER_PERMISSIONS,
    auth_mode="fake-oidc",
)
BOB_SCOPE = AccessScope(
    org_id="org-alpha",
    user_id="user-bob",
    subject_key="fake-oidc:user-bob",
    permissions=VIEWER_PERMISSIONS,
    auth_mode="fake-oidc",
)


class _DeterministicRanker:
    """In-memory SectionRanker double so Ask turns run without model downloads."""

    def rank(self, question: str, passages: list[str]) -> Ranking:
        del question
        return Ranking(scores=tuple(1.0 - idx * 0.1 for idx in range(len(passages))))


def _minimal_pdf_bytes() -> bytes:
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(612, 792).close()
    buf = io.BytesIO()
    pdf.save(buf)
    pdf.close()
    return buf.getvalue()


def _sample_docling_payload(
    title: str = "Quarterly Report", body: str = "Revenue grew by 25 percent in Q4."
) -> dict:
    doc = DoclingDocument(name="report")
    doc.add_page(page_no=1, size=Size(width=612, height=792))
    prov_head = ProvenanceItem(
        page_no=1,
        bbox=BoundingBox(l=50, t=50, r=550, b=80),
        charspan=(0, len(title)),
    )
    prov_body = ProvenanceItem(
        page_no=1,
        bbox=BoundingBox(l=50, t=100, r=550, b=140),
        charspan=(0, len(body)),
    )
    doc.add_heading(text=title, level=1, prov=prov_head)
    doc.add_text(label=DocItemLabel.TEXT, text=body, prov=prov_body)
    return doc.export_to_dict()


def _build_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, auth_mode: str) -> FastAPI:
    cfg = Settings(
        conversion_engine="remote",
        mcp_enabled=False,
        api_allowed_hosts=["localhost"],
        auth_mode=auth_mode,
        rate_limit_rpm=0,
        db_path=str(tmp_path / "ask-isolation.db"),
        upload_dir=str(tmp_path / "uploads"),
    )
    monkeypatch.setattr(factories_module, "settings", cfg)
    return create_app(cfg)


def _wire_deterministic_ask_ranker(app: FastAPI) -> None:
    state = app.state.container
    ask_service = state.ask_service
    assert ask_service is not None
    app.state.container = dataclasses.replace(
        state,
        ask_service=AskService(
            documents=ask_service._documents,
            threads=ask_service._threads,
            ranker=_DeterministicRanker(),
            chat=None,
            config=ask_service.config,
        ),
    )


def _token_headers(client: TestClient, persona: str) -> dict[str, str]:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "ask-isolation.db"))
    monkeypatch.setattr(db_module, "ARTIFACT_DIR", None)
    yield


class TestAskThreadRepositoryPerUserIsolation:
    @pytest.mark.asyncio
    async def test_same_org_users_have_isolated_threads_and_independent_clear(self) -> None:
        await db_module.init_db()

        with bind_access_scope(ALICE_SCOPE):
            await SqliteDocumentRepository().insert(
                Document(id="doc-1", filename="report.pdf", storage_path="/tmp/report.pdf")
            )
            await SqliteAnalysisRepository().insert(AnalysisJob(id="ana-1", document_id="doc-1"))

        repo = SqliteAskThreadRepository()
        now = datetime.now(UTC)
        alice_q = AskMessage(id="m-a1", role="user", content="Alice question", created_at=now)
        alice_a = AskMessage(id="m-a2", role="assistant", content="Alice answer", created_at=now)
        bob_q = AskMessage(id="m-b1", role="user", content="Bob question", created_at=now)
        bob_a = AskMessage(id="m-b2", role="assistant", content="Bob answer", created_at=now)
        forged = AskMessage(id="m-forged", role="user", content="Injected", created_at=now)

        with bind_access_scope(ALICE_SCOPE):
            alice_thread = await repo.open_thread("ana-1")
            assert alice_thread is not None
            assert await repo.open_thread("ana-1") == alice_thread
            assert await repo.append(alice_thread, [alice_q, alice_a]) is True

        with bind_access_scope(BOB_SCOPE):
            bob_thread = await repo.open_thread("ana-1")
            assert bob_thread is not None
            assert bob_thread != alice_thread
            assert await repo.open_thread("ana-1") == bob_thread
            assert await repo.list_messages("ana-1") == []
            assert await repo.list_recent("ana-1", 10) == []
            # Bob cannot append into Alice's thread_id.
            assert await repo.append(alice_thread, [forged]) is False
            assert await repo.append(alice_thread, []) is False
            assert await repo.append(bob_thread, [bob_q, bob_a]) is True

        with bind_access_scope(ALICE_SCOPE):
            assert await repo.append(bob_thread, [forged]) is False
            assert [m.content for m in await repo.list_messages("ana-1")] == [
                "Alice question",
                "Alice answer",
            ]
            assert [e.content for e in await repo.list_recent("ana-1", 10)] == [
                "Alice question",
                "Alice answer",
            ]

        with bind_access_scope(BOB_SCOPE):
            assert [m.content for m in await repo.list_messages("ana-1")] == [
                "Bob question",
                "Bob answer",
            ]
            assert [e.content for e in await repo.list_recent("ana-1", 10)] == [
                "Bob question",
                "Bob answer",
            ]
            await repo.clear("ana-1")
            assert await repo.list_messages("ana-1") == []
            assert await repo.list_recent("ana-1", 10) == []

        # Clearing Bob's thread left Alice's thread untouched.
        with bind_access_scope(ALICE_SCOPE):
            assert [m.content for m in await repo.list_messages("ana-1")] == [
                "Alice question",
                "Alice answer",
            ]
            assert await repo.open_thread("ana-1") == alice_thread


class TestAskThreadApiPerUserIsolation:
    def test_same_org_readers_keep_private_threads_and_viewer_clears_only_own_thread(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = _build_app(tmp_path, monkeypatch, auth_mode="fake-oidc")
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            _wire_deterministic_ask_ranker(app)
            alice = _token_headers(client, "alice")  # org-alpha (admin, editor)
            bob = _token_headers(client, "bob")  # org-alpha (viewer)

            upload = client.post(
                "/api/documents/upload",
                headers=alice,
                files={"file": ("quarterly.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload.status_code == 200, upload.text
            doc_id = upload.json()["id"]

            imported = client.post(
                "/api/analyses/import",
                headers=alice,
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            )
            assert imported.status_code == 200, imported.text
            analysis_id = imported.json()["id"]

            # Alice asks her question.
            alice_ask = client.post(
                f"/api/analyses/{analysis_id}/ask",
                headers=alice,
                json={"question": "Alice asks about Q4 revenue?"},
            )
            assert alice_ask.status_code == 200, alice_ask.text
            assert "event: done" in alice_ask.text

            # Bob (viewer in the same org) asks his own question on the same analysis.
            bob_ask = client.post(
                f"/api/analyses/{analysis_id}/ask",
                headers=bob,
                json={"question": "Bob asks about quarterly growth?"},
            )
            assert bob_ask.status_code == 200, bob_ask.text
            assert "event: done" in bob_ask.text

            # Each user reads strictly their own 2 messages.
            alice_thread = client.get(f"/api/analyses/{analysis_id}/ask/thread", headers=alice)
            assert alice_thread.status_code == 200, alice_thread.text
            alice_messages = alice_thread.json()["messages"]
            assert len(alice_messages) == 2
            assert alice_messages[0]["role"] == "user"
            assert alice_messages[0]["content"] == "Alice asks about Q4 revenue?"
            assert alice_messages[1]["role"] == "assistant"

            bob_thread = client.get(f"/api/analyses/{analysis_id}/ask/thread", headers=bob)
            assert bob_thread.status_code == 200, bob_thread.text
            bob_messages = bob_thread.json()["messages"]
            assert len(bob_messages) == 2
            assert bob_messages[0]["role"] == "user"
            assert bob_messages[0]["content"] == "Bob asks about quarterly growth?"
            assert bob_messages[1]["role"] == "assistant"

            # Bob (viewer, document:read only) clears his own thread -> 204.
            bob_clear = client.delete(f"/api/analyses/{analysis_id}/ask/thread", headers=bob)
            assert bob_clear.status_code == 204, bob_clear.text

            # Bob's thread is empty; Alice's 2 messages are untouched.
            assert (
                client.get(f"/api/analyses/{analysis_id}/ask/thread", headers=bob).json()[
                    "messages"
                ]
                == []
            )
            alice_after = client.get(f"/api/analyses/{analysis_id}/ask/thread", headers=alice)
            assert alice_after.status_code == 200
            alice_after_messages = alice_after.json()["messages"]
            assert len(alice_after_messages) == 2
            assert alice_after_messages[0]["content"] == "Alice asks about Q4 revenue?"

    def test_auth_mode_disabled_opens_reads_and_clears_ask_thread_cleanly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = _build_app(tmp_path, monkeypatch, auth_mode="disabled")
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            _wire_deterministic_ask_ranker(app)

            upload = client.post(
                "/api/documents/upload",
                files={"file": ("local.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload.status_code == 200, upload.text
            doc_id = upload.json()["id"]

            imported = client.post(
                "/api/analyses/import",
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            )
            assert imported.status_code == 200, imported.text
            analysis_id = imported.json()["id"]

            ask_resp = client.post(
                f"/api/analyses/{analysis_id}/ask",
                json={"question": "What happened in Q4?"},
            )
            assert ask_resp.status_code == 200, ask_resp.text
            assert "event: done" in ask_resp.text

            thread_resp = client.get(f"/api/analyses/{analysis_id}/ask/thread")
            assert thread_resp.status_code == 200, thread_resp.text
            messages = thread_resp.json()["messages"]
            assert len(messages) == 2
            assert messages[0]["content"] == "What happened in Q4?"

            clear_resp = client.delete(f"/api/analyses/{analysis_id}/ask/thread")
            assert clear_resp.status_code == 204, clear_resp.text
            assert client.get(f"/api/analyses/{analysis_id}/ask/thread").json()["messages"] == []
