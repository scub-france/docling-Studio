"""Tests for the Store and DocumentStoreLink repositories (#203)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from domain.authorization import AccessScope
from domain.models import Document, DocumentStoreLink, Store
from domain.value_objects import DocumentStoreLinkState, StoreKind
from persistence import database
from persistence.database import configure_database, init_db
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
from persistence.store_repo import SqliteStoreRepository


@pytest.fixture(autouse=True)
async def setup_db(monkeypatch, tmp_path):
    db_path = str(tmp_path / "test.db")
    monkeypatch.setattr("persistence.database.DB_PATH", db_path)
    await init_db()
    yield


@pytest.fixture
def store_repo():
    return SqliteStoreRepository()


@pytest.fixture
def link_repo():
    return SqliteDocumentStoreLinkRepository()


@pytest.fixture
def document_repo():
    return SqliteDocumentRepository()


class TestStoreRepo:
    async def test_default_store_seeded_on_init(self, store_repo):
        """init_db() must seed exactly one `default` store on a fresh DB."""
        default = await store_repo.find_by_slug("default")
        assert default is not None
        assert default.slug == "default"
        assert default.is_default is True
        assert default.kind == StoreKind.OPENSEARCH

    async def test_seed_is_idempotent(self, store_repo):
        """Re-running init_db() must not create a second default store."""
        await init_db()
        await init_db()
        all_stores = await store_repo.find_all()
        slugs = [s.slug for s in all_stores]
        assert slugs.count("default") == 1

    async def test_configure_database_sets_file_and_embedder(
        self, monkeypatch, tmp_path, store_repo
    ):
        """The composition root picks the file and the seeded embedder."""
        # Restored after the test, as `configure_database` rebinds both.
        monkeypatch.setattr(database, "DB_PATH", database.DB_PATH)
        monkeypatch.setattr(database, "_DEFAULT_EMBEDDER", database._DEFAULT_EMBEDDER)
        path = tmp_path / "configured.db"

        configure_database(str(path), "e5-large")
        await init_db()

        assert path.is_file()
        default = await store_repo.find_by_slug("default")
        assert default is not None
        assert default.embedder == "e5-large"

    async def test_insert_and_find_by_slug(self, store_repo):
        store = Store(
            id="s-rh",
            name="rh-corpus-v3",
            slug="rh-corpus-v3",
            kind=StoreKind.OPENSEARCH,
            embedder="bge-m3",
            config={"index_name": "rh-corpus-v3"},
        )
        await store_repo.insert(store)

        found = await store_repo.find_by_slug("rh-corpus-v3")
        assert found is not None
        assert found.embedder == "bge-m3"
        assert found.config == {"index_name": "rh-corpus-v3"}

    async def test_find_all_orders_default_first(self, store_repo):
        await store_repo.insert(
            Store(
                id="s-rh",
                name="rh",
                slug="rh",
                kind=StoreKind.OPENSEARCH,
                embedder="bge-m3",
            )
        )
        await store_repo.insert(
            Store(
                id="s-legal",
                name="legal",
                slug="legal",
                kind=StoreKind.OPENSEARCH,
                embedder="bge-m3",
            )
        )
        all_stores = await store_repo.find_all()
        assert all_stores[0].slug == "default"  # seeded default comes first

    async def test_find_by_name(self, store_repo):
        await store_repo.insert(
            Store(
                id="s-rh",
                name="rh-corpus",
                slug="rh-corpus",
                kind=StoreKind.OPENSEARCH,
                embedder="bge-m3",
            )
        )
        found = await store_repo.find_by_name("rh-corpus")
        assert found is not None
        assert found.slug == "rh-corpus"
        assert await store_repo.find_by_name("missing") is None

    async def test_update_replaces_mutable_fields(self, store_repo):
        await store_repo.insert(
            Store(
                id="s-rh",
                name="rh",
                slug="rh",
                kind=StoreKind.OPENSEARCH,
                embedder="bge-m3",
                config={"index_name": "rh"},
            )
        )
        store = await store_repo.find_by_id("s-rh")
        assert store is not None
        store.embedder = "bge-large"
        store.config = {"index_name": "rh-v2"}
        store.name = "rh-v2"
        await store_repo.update(store)

        reloaded = await store_repo.find_by_id("s-rh")
        assert reloaded is not None
        assert reloaded.embedder == "bge-large"
        assert reloaded.config == {"index_name": "rh-v2"}
        assert reloaded.name == "rh-v2"

    async def test_clear_default_except_promotes_single_winner(self, store_repo):
        # Seeded default is the original; insert another candidate as default.
        await store_repo.insert(
            Store(
                id="s-new",
                name="new",
                slug="new",
                kind=StoreKind.OPENSEARCH,
                embedder="bge-m3",
                is_default=True,
            )
        )
        await store_repo.clear_default_except("s-new")
        defaults = [s for s in await store_repo.find_all() if s.is_default]
        assert len(defaults) == 1
        assert defaults[0].id == "s-new"

    async def test_delete_returns_true_when_removed(self, store_repo):
        await store_repo.insert(
            Store(
                id="s-tmp",
                name="tmp",
                slug="tmp",
                kind=StoreKind.OPENSEARCH,
                embedder="bge-m3",
            )
        )
        assert await store_repo.delete("s-tmp") is True
        assert await store_repo.find_by_id("s-tmp") is None
        assert await store_repo.delete("s-tmp") is False


class TestStoreConnectionCredentials:
    """Coverage for #279 — connection_uri/username and the
    sealed-at-rest password path. The plaintext never appears on the
    Store dataclass; it travels through explicit repo methods.
    """

    @pytest.fixture(autouse=True)
    def _fernet_key(self, monkeypatch):
        # Tests need a working STORE_SECRET_KEY so the Fernet box can
        # seal / open. Generate a fresh key per test and reset the
        # cached singleton so prior tests don't leak through.
        from infra.secrets import generate_key, reset_fernet_box

        reset_fernet_box()
        monkeypatch.setenv("STORE_SECRET_KEY", generate_key())
        yield
        reset_fernet_box()

    async def test_uri_and_username_round_trip_through_insert_find(self, store_repo):
        await store_repo.insert(
            Store(
                id="s-neo",
                name="Neo4j Local",
                slug="neo4j-local",
                kind=StoreKind.NEO4J,
                embedder="bge-m3",
                connection_uri="bolt://localhost:7687",
                connection_username="neo4j",
            )
        )
        found = await store_repo.find_by_slug("neo4j-local")
        assert found is not None
        assert found.connection_uri == "bolt://localhost:7687"
        assert found.connection_username == "neo4j"
        # No password was set — the indicator flag must be False.
        assert found.has_connection_password is False

    async def test_password_sealed_on_insert_and_opened_on_read(self, store_repo):
        await store_repo.insert(
            Store(
                id="s-secret",
                name="Secret",
                slug="secret",
                kind=StoreKind.NEO4J,
                embedder="bge-m3",
                connection_uri="bolt://x:7687",
                connection_username="neo4j",
            ),
            password="my-super-secret",
        )
        found = await store_repo.find_by_id("s-secret")
        assert found is not None
        # Presence flag is True, but the plaintext is NOT on the dataclass.
        assert found.has_connection_password is True
        assert not hasattr(found, "connection_password")
        # Plaintext is only accessible via the explicit getter.
        plaintext = await store_repo.get_connection_password("s-secret")
        assert plaintext == "my-super-secret"

    async def test_plaintext_never_appears_in_dataclass_repr(self, store_repo):
        # Belt-and-braces: even if someone logs a Store, the password
        # must not be in the string representation.
        await store_repo.insert(
            Store(id="s-repr", name="repr", slug="repr", kind=StoreKind.NEO4J, embedder="b"),
            password="leaky-password",
        )
        s = await store_repo.find_by_id("s-repr")
        assert "leaky-password" not in repr(s)
        assert "leaky-password" not in str(s)

    async def test_set_connection_password_writes_and_overwrites(self, store_repo):
        await store_repo.insert(
            Store(id="s-p", name="p", slug="p", kind=StoreKind.NEO4J, embedder="b"),
        )
        # Initially no password.
        assert await store_repo.get_connection_password("s-p") is None
        # Set it.
        ok = await store_repo.set_connection_password("s-p", "first")
        assert ok is True
        assert await store_repo.get_connection_password("s-p") == "first"
        # Overwrite.
        await store_repo.set_connection_password("s-p", "second")
        assert await store_repo.get_connection_password("s-p") == "second"
        # The has-password flag flips with it.
        s = await store_repo.find_by_id("s-p")
        assert s.has_connection_password is True

    async def test_set_connection_password_none_clears_the_seal(self, store_repo):
        await store_repo.insert(
            Store(id="s-c", name="c", slug="c", kind=StoreKind.NEO4J, embedder="b"),
            password="will-be-cleared",
        )
        await store_repo.set_connection_password("s-c", None)
        assert await store_repo.get_connection_password("s-c") is None
        s = await store_repo.find_by_id("s-c")
        assert s.has_connection_password is False

    async def test_get_connection_password_returns_none_for_unknown_store(self, store_repo):
        # Defensive — callers should always check existence first, but
        # the contract is "None on missing".
        assert await store_repo.get_connection_password("ghost") is None

    async def test_set_connection_password_returns_false_for_unknown_store(self, store_repo):
        assert await store_repo.set_connection_password("ghost", "x") is False

    async def test_update_does_not_touch_the_sealed_password(self, store_repo):
        await store_repo.insert(
            Store(id="s-u", name="u", slug="u", kind=StoreKind.NEO4J, embedder="b"),
            password="keep-me",
        )
        # PATCH the user-facing fields. Password write path is separate,
        # so the password must survive this update untouched.
        s = await store_repo.find_by_id("s-u")
        s.name = "updated"
        s.connection_uri = "bolt://other:7687"
        await store_repo.update(s)
        assert await store_repo.get_connection_password("s-u") == "keep-me"
        reloaded = await store_repo.find_by_id("s-u")
        assert reloaded.name == "updated"
        assert reloaded.connection_uri == "bolt://other:7687"

    async def test_clear_password_works_without_fernet_key(self, store_repo, monkeypatch):
        """Clearing a password is a NULL-write that does not invoke
        Fernet — it must work even on a backend booted without
        STORE_SECRET_KEY. Operators recovering from a lost key rely
        on this.
        """
        from infra.secrets import reset_fernet_box

        await store_repo.insert(
            Store(id="s-recovery", name="r", slug="r", kind=StoreKind.NEO4J, embedder="b"),
        )
        # Wipe the env var and the cached box.
        monkeypatch.delenv("STORE_SECRET_KEY", raising=False)
        reset_fernet_box()
        # Clear must still succeed.
        assert await store_repo.set_connection_password("s-recovery", None) is True


class TestDocumentStoreLinkRepo:
    async def _seed_doc(self, document_repo, doc_id: str = "doc-1") -> Document:
        doc = Document(id=doc_id, filename="t.pdf", storage_path="/tmp/t.pdf")
        await document_repo.insert(doc, scope=AccessScope.system_default())
        return doc

    async def test_upsert_creates_then_updates(self, link_repo, document_repo):
        await self._seed_doc(document_repo)
        link = DocumentStoreLink(
            id="l-1",
            document_id="doc-1",
            store_id="default",
            state=DocumentStoreLinkState.INGESTED,
        )
        await link_repo.upsert(link)

        # Update same (doc, store) — no second row.
        link.mark_ingested(
            hash_="abc123",
            at=datetime(2026, 4, 29, 12, tzinfo=UTC),
            run_id="run-1",
        )
        await link_repo.upsert(link)

        all_for_doc = await link_repo.find_for_document("doc-1")
        assert len(all_for_doc) == 1
        assert all_for_doc[0].chunkset_hash == "abc123"
        assert all_for_doc[0].last_run_id == "run-1"

    async def test_unique_constraint_on_doc_store_pair(self, link_repo, document_repo):
        """Two links with the same (doc, store) collapse to one via upsert."""
        await self._seed_doc(document_repo)
        await link_repo.upsert(
            DocumentStoreLink(
                id="l-1",
                document_id="doc-1",
                store_id="default",
                state=DocumentStoreLinkState.INGESTED,
            )
        )
        await link_repo.upsert(
            DocumentStoreLink(
                id="l-2",
                document_id="doc-1",
                store_id="default",
                state=DocumentStoreLinkState.STALE,
            )
        )
        rows = await link_repo.find_for_document("doc-1")
        assert len(rows) == 1
        assert rows[0].state == DocumentStoreLinkState.STALE

    async def test_find_one_returns_none_when_absent(self, link_repo, document_repo):
        await self._seed_doc(document_repo)
        assert await link_repo.find_one("doc-1", "default") is None

    async def test_cascade_delete_when_doc_removed(self, link_repo, document_repo):
        await self._seed_doc(document_repo)
        await link_repo.upsert(
            DocumentStoreLink(
                id="l-1",
                document_id="doc-1",
                store_id="default",
                state=DocumentStoreLinkState.INGESTED,
            )
        )
        await document_repo.delete("doc-1", scope=AccessScope.system_default())
        rows = await link_repo.find_for_document("doc-1")
        assert rows == []

    async def test_state_round_trips(self, link_repo, document_repo):
        await self._seed_doc(document_repo)
        for state in DocumentStoreLinkState:
            link = DocumentStoreLink(
                id=f"l-{state.value}",
                document_id="doc-1",
                store_id=f"store-{state.value}",
                state=state,
            )
            # Need a store row for FK; seed minimal stores.
            from persistence.store_repo import SqliteStoreRepository

            await SqliteStoreRepository().insert(
                Store(
                    id=f"store-{state.value}",
                    name=f"s-{state.value}",
                    slug=f"s-{state.value}",
                    kind=StoreKind.OPENSEARCH,
                    embedder="bge-m3",
                )
            )
            await link_repo.upsert(link)
            found = await link_repo.find_one("doc-1", f"store-{state.value}")
            assert found is not None
            assert found.state == state
