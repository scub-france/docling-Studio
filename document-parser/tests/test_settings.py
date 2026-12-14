"""Tests for Settings — environment variable parsing and defaults."""

from __future__ import annotations

import os

import pytest

from infra.settings import Settings


class TestSettingsDefaults:
    def test_default_values(self):
        s = Settings()
        assert s.app_version == "dev"
        assert s.conversion_engine == "local"
        assert s.deployment_mode == "self-hosted"
        assert s.docling_serve_url == "http://localhost:5001"
        assert s.docling_serve_api_key is None
        assert s.conversion_timeout == 900
        assert s.document_timeout == 120.0
        assert s.lock_timeout == 300
        assert s.max_page_count == 0
        assert s.max_file_size_mb == 50
        assert s.max_paste_image_size_mb == 10
        assert s.paste_allowed_image_types == ["image/png", "image/jpeg", "image/webp"]
        assert s.batch_page_size == 0
        assert s.analysis_editor_enabled is True
        assert s.sample_document_enabled is True
        assert s.upload_dir == "./uploads"
        assert s.db_path == "./data/docling_studio.db"
        assert "http://localhost:3000" in s.cors_origins

    def test_frozen(self):
        """Settings should be immutable."""
        import pytest

        s = Settings()
        with pytest.raises(AttributeError):
            s.upload_dir = "/other"  # type: ignore[misc]


class TestSettingsValidation:
    def test_negative_document_timeout_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="document_timeout must be > 0"):
            Settings(document_timeout=-1.0)

    def test_zero_document_timeout_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="document_timeout must be > 0"):
            Settings(document_timeout=0)

    def test_negative_conversion_timeout_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="conversion_timeout must be > 0"):
            Settings(conversion_timeout=-1)

    def test_zero_max_concurrent_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="max_concurrent_analyses must be >= 1"):
            Settings(max_concurrent_analyses=0)

    def test_negative_max_page_count_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="max_page_count must be >= 0"):
            Settings(max_page_count=-1)

    def test_negative_max_file_size_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="max_file_size must be >= 0"):
            Settings(max_file_size=-1)

    def test_negative_max_file_size_mb_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="max_file_size_mb must be >= 0"):
            Settings(max_file_size_mb=-1)

    def test_negative_max_paste_image_size_mb_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="max_paste_image_size_mb must be >= 0"):
            Settings(max_paste_image_size_mb=-1)

    def test_empty_paste_allowed_image_types_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="paste_allowed_image_types must not be empty"):
            Settings(paste_allowed_image_types=[])

    def test_zero_max_file_size_mb_accepted(self):
        s = Settings(max_file_size_mb=0)
        assert s.max_file_size_mb == 0

    def test_positive_max_file_size_mb_accepted(self):
        s = Settings(max_file_size_mb=100)
        assert s.max_file_size_mb == 100

    def test_negative_batch_page_size_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="batch_page_size must be >= 0"):
            Settings(batch_page_size=-1)

    def test_zero_batch_page_size_accepted(self):
        s = Settings(batch_page_size=0)
        assert s.batch_page_size == 0

    def test_positive_batch_page_size_accepted(self):
        s = Settings(batch_page_size=10)
        assert s.batch_page_size == 10

    def test_zero_lock_timeout_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="lock_timeout must be > 0"):
            Settings(lock_timeout=0)

    def test_invalid_table_mode_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="default_table_mode must be"):
            Settings(default_table_mode="turbo")

    def test_cascade_document_ge_lock_rejected(self):
        import pytest

        with pytest.raises(ValueError, match=r"document_timeout.*< lock_timeout"):
            Settings(document_timeout=400.0, lock_timeout=300, conversion_timeout=900)

    def test_cascade_lock_ge_conversion_rejected(self):
        import pytest

        with pytest.raises(ValueError, match=r"lock_timeout.*< conversion_timeout"):
            Settings(document_timeout=100.0, lock_timeout=900, conversion_timeout=900)

    def test_cascade_valid_ordering_accepted(self):
        s = Settings(document_timeout=60.0, lock_timeout=300, conversion_timeout=900)
        assert s.document_timeout < s.lock_timeout < s.conversion_timeout

    def test_multiple_errors_reported(self):
        import pytest

        with pytest.raises(ValueError, match="document_timeout") as exc_info:
            Settings(document_timeout=-1, conversion_timeout=-1)
        assert "conversion_timeout" in str(exc_info.value)


class TestAskModelFromEnv:
    """The variables keep their names (the deployment contract); the fields
    are Ask's."""

    def test_the_variables_fill_the_ask_fields(self, monkeypatch):
        monkeypatch.setenv("REASONING_ENABLED", "true")
        monkeypatch.setenv("OLLAMA_HOST", "http://gpu:11434")
        monkeypatch.setenv("REASONING_MODEL_ID", "qwen3:8b")
        monkeypatch.setenv("ASK_CHAT_MODEL", "tetra")

        s = Settings.from_env()

        assert (s.ask_model_enabled, s.ollama_host, s.ollama_model, s.ask_provider) == (
            True,
            "http://gpu:11434",
            "qwen3:8b",
            "tetra",
        )

    def test_the_variables_of_the_removed_agent_are_not_read(self, monkeypatch):
        """REASONING_MAX_ITERATIONS and LLM_PROVIDER_TYPE no longer mean
        anything: whatever they hold, the settings load."""
        monkeypatch.setenv("REASONING_MAX_ITERATIONS", "not a number")
        monkeypatch.setenv("LLM_PROVIDER_TYPE", "openai")

        s = Settings.from_env()

        assert not hasattr(s, "reasoning_max_iterations")
        assert not hasattr(s, "llm_provider_type")


class TestFlagsFromEnv:
    def test_analysis_editor_can_be_disabled_from_env(self, monkeypatch):
        monkeypatch.setenv("ANALYSIS_EDITOR_ENABLED", "false")
        assert Settings.from_env().analysis_editor_enabled is False

    def test_sample_document_can_be_disabled_from_env(self, monkeypatch):
        monkeypatch.setenv("SAMPLE_DOCUMENT_ENABLED", "false")
        assert Settings.from_env().sample_document_enabled is False

    def test_an_empty_mcp_allowed_hosts_keeps_the_localhost_default(self, monkeypatch):
        monkeypatch.setenv("MCP_ALLOWED_HOSTS", "")
        assert Settings.from_env().mcp_allowed_hosts == ["127.0.0.1:*", "localhost:*", "[::1]:*"]

    def test_the_citation_card_is_off_unless_asked_for(self, monkeypatch):
        monkeypatch.delenv("MCP_CITATION_CARD", raising=False)
        assert Settings.from_env().mcp_citation_card is False
        monkeypatch.setenv("MCP_CITATION_CARD", "true")
        assert Settings.from_env().mcp_citation_card is True


class TestMcpEnabled:
    """MCP starts with the backend, except on the Hugging Face Space."""

    def test_on_by_default(self, monkeypatch):
        assert Settings().mcp_enabled is True
        monkeypatch.delenv("MCP_ENABLED", raising=False)
        monkeypatch.delenv("DEPLOYMENT_MODE", raising=False)
        assert Settings.from_env().mcp_enabled is True

    def test_off_when_set_off(self, monkeypatch):
        monkeypatch.setenv("MCP_ENABLED", "false")
        assert Settings.from_env().mcp_enabled is False

    def test_off_by_default_on_the_hugging_face_space(self, monkeypatch):
        monkeypatch.delenv("MCP_ENABLED", raising=False)
        monkeypatch.setenv("DEPLOYMENT_MODE", "huggingface")
        assert Settings.from_env().mcp_enabled is False

    def test_the_space_can_still_set_it_on(self, monkeypatch):
        monkeypatch.setenv("DEPLOYMENT_MODE", "huggingface")
        monkeypatch.setenv("MCP_ENABLED", "true")
        assert Settings.from_env().mcp_enabled is True


class TestAskMode:
    """ASK_MODE — whether the UI shows Ask; hidden unless asked for."""

    def test_hidden_by_default(self, monkeypatch):
        assert Settings().ask_mode == "hidden"
        monkeypatch.delenv("ASK_MODE", raising=False)
        assert Settings.from_env().ask_mode == "hidden"

    def test_visible_from_env(self, monkeypatch):
        monkeypatch.setenv("ASK_MODE", " Visible ")
        assert Settings.from_env().ask_mode == "visible"

    def test_an_empty_value_keeps_it_hidden(self, monkeypatch):
        monkeypatch.setenv("ASK_MODE", "")
        assert Settings.from_env().ask_mode == "hidden"

    def test_an_unknown_value_is_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="ask_mode must be 'hidden' or 'visible'"):
            Settings(ask_mode="shown")


class TestChatMode:
    """CHAT_MODE — whether Chat runs and the UI shows it; hidden unless asked for."""

    def test_hidden_by_default(self, monkeypatch):
        assert Settings().chat_mode == "hidden"
        monkeypatch.delenv("CHAT_MODE", raising=False)
        assert Settings.from_env().chat_mode == "hidden"

    def test_visible_from_env(self, monkeypatch):
        monkeypatch.setenv("CHAT_MODE", " Visible ")
        assert Settings.from_env().chat_mode == "visible"

    def test_an_empty_value_keeps_it_hidden(self, monkeypatch):
        monkeypatch.setenv("CHAT_MODE", "")
        assert Settings.from_env().chat_mode == "hidden"

    def test_an_unknown_value_is_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="chat_mode must be 'hidden' or 'visible'"):
            Settings(chat_mode="shown")


class TestChatSelection:
    """How many documents Chat keeps for a question, and how many cards the
    ranker scores."""

    def test_defaults(self, monkeypatch):
        monkeypatch.delenv("CHAT_DOCUMENTS_PER_TURN", raising=False)
        monkeypatch.delenv("CHAT_CARD_PREFILTER", raising=False)
        loaded = Settings.from_env()
        assert (loaded.chat_documents_per_turn, loaded.chat_card_prefilter) == (4, 100)

    def test_from_env_and_an_empty_value_keeps_the_default(self, monkeypatch):
        monkeypatch.setenv("CHAT_DOCUMENTS_PER_TURN", "2")
        monkeypatch.setenv("CHAT_CARD_PREFILTER", "")
        loaded = Settings.from_env()
        assert (loaded.chat_documents_per_turn, loaded.chat_card_prefilter) == (2, 100)

    @pytest.mark.parametrize("kept", [0, 9])
    def test_a_turn_keeps_one_to_eight_documents(self, kept: int):
        with pytest.raises(ValueError, match="chat_documents_per_turn must be between 1 and 8"):
            Settings(chat_documents_per_turn=kept)

    def test_the_prefilter_lets_through_at_least_what_a_turn_keeps(self):
        with pytest.raises(ValueError, match="chat_card_prefilter must be at least"):
            Settings(chat_documents_per_turn=4, chat_card_prefilter=3)


class TestChatTurnDeadline:
    """How long a chat turn may take before it is stopped."""

    def test_default(self, monkeypatch):
        monkeypatch.delenv("CHAT_TURN_DEADLINE_SECONDS", raising=False)
        assert Settings.from_env().chat_turn_deadline_seconds == 180.0

    def test_from_env_and_an_empty_value_keeps_the_default(self, monkeypatch):
        monkeypatch.setenv("CHAT_TURN_DEADLINE_SECONDS", "45.5")
        assert Settings.from_env().chat_turn_deadline_seconds == 45.5
        monkeypatch.setenv("CHAT_TURN_DEADLINE_SECONDS", "")
        assert Settings.from_env().chat_turn_deadline_seconds == 180.0

    @pytest.mark.parametrize("seconds", [0, -5])
    def test_a_turn_is_given_some_time(self, seconds: float):
        with pytest.raises(ValueError, match="chat_turn_deadline_seconds must be positive"):
            Settings(chat_turn_deadline_seconds=seconds)


class TestAsk:
    """#462 — what ranks the sections, how many are read a round, and the
    model that writes the answer."""

    _ENV = ("ASK_RANKER", "ASK_RANKER_MODEL", "ASK_SECTIONS_PER_ROUND", "ASK_CHAT_MODEL")

    def test_defaults(self, monkeypatch):
        for name in self._ENV:
            monkeypatch.delenv(name, raising=False)

        for s in (Settings(), Settings.from_env()):
            assert s.ask_ranker == "auto"
            assert s.ask_ranker_model == "ibm-granite/granite-embedding-reranker-english-r2"
            assert s.ask_sections_per_round == 3
            assert s.ask_provider == "ollama"

    def test_from_env(self, monkeypatch):
        monkeypatch.setenv("ASK_RANKER", " Lexical ")
        monkeypatch.setenv("ASK_RANKER_MODEL", " /models/granite-fine-tuned ")
        monkeypatch.setenv("ASK_SECTIONS_PER_ROUND", "5")
        monkeypatch.setenv("ASK_CHAT_MODEL", "STUB")

        s = Settings.from_env()

        assert s.ask_ranker == "lexical"
        assert s.ask_ranker_model == "/models/granite-fine-tuned"
        assert s.ask_sections_per_round == 5
        assert s.ask_provider == "stub"

    def test_empty_values_count_as_unset(self, monkeypatch):
        """Compose passes `${ASK_RANKER:-}` through."""
        for name in self._ENV:
            monkeypatch.setenv(name, "")

        s = Settings.from_env()

        assert (s.ask_ranker, s.ask_sections_per_round, s.ask_provider) == ("auto", 3, "ollama")
        assert s.ask_ranker_model == Settings().ask_ranker_model

    def test_unknown_values_are_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="ask_ranker must be one of"):
            Settings(ask_ranker="bm25")
        with pytest.raises(ValueError, match="ask_provider must be one of"):
            Settings(ask_provider="cohere")
        with pytest.raises(ValueError, match="ask_ranker_model must not be empty"):
            Settings(ask_ranker_model="  ")

    def test_sections_per_round_is_bounded(self):
        import pytest

        for value in (0, 11):
            with pytest.raises(ValueError, match="ask_sections_per_round must be between 1 and 10"):
                Settings(ask_sections_per_round=value)
        assert Settings(ask_sections_per_round=10).ask_sections_per_round == 10


class TestAskEnvironmentRead:
    """01-1.4.2 — the answer temperature and the provider keys are read here,
    with the other settings, and handed in by the composition root."""

    def test_the_temperature_defaults_and_is_read(self, monkeypatch):
        monkeypatch.delenv("ASK_TEMPERATURE", raising=False)
        assert Settings().ask_temperature == Settings.from_env().ask_temperature == 0.6
        monkeypatch.setenv("ASK_TEMPERATURE", "0")
        assert Settings.from_env().ask_temperature == 0.0

    def test_a_temperature_that_is_no_number_keeps_the_default(self, monkeypatch, caplog):
        monkeypatch.setenv("ASK_TEMPERATURE", "warm")

        with caplog.at_level("WARNING", logger="infra.settings"):
            assert Settings.from_env().ask_temperature == 0.6

        assert "ASK_TEMPERATURE='warm' is not a number" in caplog.text

    def test_each_hosted_key_is_read_blank_being_none(self, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", " sk-test ")
        monkeypatch.setenv("MISTRAL_API_KEY", "  ")
        monkeypatch.delenv("GROQ_API_KEY", raising=False)

        keys = Settings.from_env().hosted_api_keys

        assert keys["openai"] == "sk-test"
        assert keys["mistral"] is None and keys["groq"] is None
        assert "custom" not in keys

    def test_the_keys_stay_out_of_the_repr(self):
        assert "sk-secret" not in repr(Settings(hosted_api_keys={"openai": "sk-secret"}))


class TestReadOnly:
    """The runtime settings refuse writes on the Hugging Face Space only."""

    def test_read_only_on_the_space_only(self):
        assert Settings(deployment_mode="huggingface").read_only is True
        assert Settings().read_only is False


class TestMcpMaxRounds:
    """#364 — the round cap is a bounded bootstrap default."""

    def test_default_is_five(self):
        assert Settings().mcp_max_rounds == 5

    def test_from_env(self, monkeypatch):
        monkeypatch.setenv("MCP_MAX_ROUNDS", "3")
        assert Settings.from_env().mcp_max_rounds == 3

    def test_out_of_bounds_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="mcp_max_rounds"):
            Settings(mcp_max_rounds=0)
        with pytest.raises(ValueError, match="mcp_max_rounds"):
            Settings(mcp_max_rounds=21)


class TestSettingsFromEnv:
    def test_reads_env_vars(self, monkeypatch):
        monkeypatch.setenv("APP_VERSION", "1.2.3")
        monkeypatch.setenv("CONVERSION_ENGINE", "remote")
        monkeypatch.setenv("DEPLOYMENT_MODE", "huggingface")
        monkeypatch.setenv("DOCLING_SERVE_URL", "http://serve:9000")
        monkeypatch.setenv("DOCLING_SERVE_API_KEY", "secret-key")
        monkeypatch.setenv("CONVERSION_TIMEOUT", "1200")
        monkeypatch.setenv("DOCUMENT_TIMEOUT", "60.0")
        monkeypatch.setenv("LOCK_TIMEOUT", "600")
        monkeypatch.setenv("MAX_PAGE_COUNT", "20")
        monkeypatch.setenv("MAX_FILE_SIZE_MB", "100")
        monkeypatch.setenv("BATCH_PAGE_SIZE", "15")
        monkeypatch.setenv("UPLOAD_DIR", "/data/uploads")
        monkeypatch.setenv("DB_PATH", "/data/test.db")
        monkeypatch.setenv("CORS_ORIGINS", "http://a.com, http://b.com")
        monkeypatch.setenv("ANALYSIS_EDITOR_ENABLED", "false")

        s = Settings.from_env()

        assert s.app_version == "1.2.3"
        assert s.conversion_engine == "remote"
        assert s.deployment_mode == "huggingface"
        assert s.docling_serve_url == "http://serve:9000"
        assert s.docling_serve_api_key == "secret-key"
        assert s.conversion_timeout == 1200
        assert s.lock_timeout == 600
        assert s.document_timeout == 60.0
        assert s.max_page_count == 20
        assert s.max_file_size_mb == 100
        assert s.batch_page_size == 15
        assert s.upload_dir == "/data/uploads"
        assert s.db_path == "/data/test.db"
        assert s.cors_origins == ["http://a.com", "http://b.com"]
        assert s.analysis_editor_enabled is False

    def test_defaults_when_env_empty(self, monkeypatch):
        """When no env vars set, from_env returns sensible defaults."""
        for key in (
            "APP_VERSION",
            "CONVERSION_ENGINE",
            "DEPLOYMENT_MODE",
            "DOCLING_SERVE_URL",
            "DOCLING_SERVE_API_KEY",
            "CONVERSION_TIMEOUT",
            "MAX_PAGE_COUNT",
            "UPLOAD_DIR",
            "DB_PATH",
            "CORS_ORIGINS",
            "ANALYSIS_EDITOR_ENABLED",
            "SAMPLE_DOCUMENT_ENABLED",
        ):
            monkeypatch.delenv(key, raising=False)

        s = Settings.from_env()

        assert s.app_version == "dev"
        assert s.conversion_engine == "local"
        assert s.conversion_timeout == 900
        assert s.max_page_count == 0

    def test_an_empty_environment_gives_the_dataclass_defaults(self, monkeypatch):
        """Each default is declared once, on the field (audit 5.3)."""
        monkeypatch.setattr(os, "environ", {})
        assert Settings.from_env() == Settings()

    def test_the_space_turns_mcp_off_by_default(self, monkeypatch):
        monkeypatch.setattr(os, "environ", {"DEPLOYMENT_MODE": "huggingface"})
        assert Settings.from_env().mcp_enabled is False

    def test_default_embedder_from_env(self, monkeypatch):
        monkeypatch.setenv("DEFAULT_EMBEDDER", "e5-large")
        assert Settings.from_env().default_embedder == "e5-large"

    def test_default_embedder_defaults_to_bge_m3(self, monkeypatch):
        monkeypatch.delenv("DEFAULT_EMBEDDER", raising=False)
        assert Settings.from_env().default_embedder == "bge-m3"

    def test_store_secret_key_is_read_when_asked(self, monkeypatch):
        """The Fernet box reads the key at call time, not from the snapshot."""
        from infra.settings import read_store_secret_key

        monkeypatch.setenv("STORE_SECRET_KEY", "first")
        assert read_store_secret_key() == "first"
        monkeypatch.setenv("STORE_SECRET_KEY", "second")
        assert read_store_secret_key() == "second"

    def test_cors_origins_split(self, monkeypatch):
        monkeypatch.setenv("CORS_ORIGINS", "http://a.com,http://b.com,http://c.com")
        s = Settings.from_env()
        assert len(s.cors_origins) == 3
        assert s.cors_origins[2] == "http://c.com"


class TestChatProofRelates:
    """Whether the ranker looks at the relation of a sentence to its passage."""

    def test_off_by_default_and_read_from_env(self, monkeypatch):
        monkeypatch.delenv("CHAT_PROOF_RELATES", raising=False)
        assert Settings.from_env().chat_proof_relates == "off"
        monkeypatch.setenv("CHAT_PROOF_RELATES", "on")
        assert Settings.from_env().chat_proof_relates == "on"
        monkeypatch.setenv("CHAT_PROOF_RELATES", "")
        assert Settings.from_env().chat_proof_relates == "off"

    def test_an_unknown_value_is_rejected(self):
        with pytest.raises(ValueError, match="chat_proof_relates must be 'off' or 'on'"):
            Settings(chat_proof_relates="maybe")
