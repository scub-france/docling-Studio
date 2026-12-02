"""Tests for Settings — environment variable parsing and defaults."""

from __future__ import annotations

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
        assert s.chunking_enabled is True
        assert s.ingestion_enabled is True
        assert s.graph_view_enabled is True
        assert s.analysis_import_enabled is True
        assert s.paste_image_enabled is True
        assert s.admin_config_write_enabled is True
        assert s.disclaimer_banner_enabled is False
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


class TestReasoningMaxIterations:
    """#317 — the RAG loop cap is a bounded bootstrap default."""

    def test_default_is_five(self):
        assert Settings().reasoning_max_iterations == 5

    def test_from_env(self, monkeypatch):
        monkeypatch.setenv("REASONING_MAX_ITERATIONS", "9")
        assert Settings.from_env().reasoning_max_iterations == 9

    def test_analysis_editor_can_be_disabled_from_env(self, monkeypatch):
        monkeypatch.setenv("ANALYSIS_EDITOR_ENABLED", "false")
        assert Settings.from_env().analysis_editor_enabled is False

    def test_an_empty_mcp_allowed_hosts_keeps_the_localhost_default(self, monkeypatch):
        monkeypatch.setenv("MCP_ALLOWED_HOSTS", "")
        assert Settings.from_env().mcp_allowed_hosts == ["127.0.0.1:*", "localhost:*", "[::1]:*"]

    def test_the_citation_card_is_off_unless_asked_for(self, monkeypatch):
        monkeypatch.delenv("MCP_CITATION_CARD", raising=False)
        assert Settings.from_env().mcp_citation_card is False
        monkeypatch.setenv("MCP_CITATION_CARD", "true")
        assert Settings.from_env().mcp_citation_card is True

    def test_out_of_bounds_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="reasoning_max_iterations"):
            Settings(reasoning_max_iterations=0)
        with pytest.raises(ValueError, match="reasoning_max_iterations"):
            Settings(reasoning_max_iterations=21)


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
        ):
            monkeypatch.delenv(key, raising=False)

        s = Settings.from_env()

        assert s.app_version == "dev"
        assert s.conversion_engine == "local"
        assert s.conversion_timeout == 900
        assert s.max_page_count == 0

    def test_cors_origins_split(self, monkeypatch):
        monkeypatch.setenv("CORS_ORIGINS", "http://a.com,http://b.com,http://c.com")
        s = Settings.from_env()
        assert len(s.cors_origins) == 3
        assert s.cors_origins[2] == "http://c.com"


class TestAuthAndFeatureFlagSettings:
    def test_defaults(self):
        s = Settings()
        assert s.auth_mode == "disabled"
        assert s.oidc_issuer_url == ""
        assert s.oidc_client_id == "docling-studio"
        assert s.oidc_audience == ""
        assert s.oidc_claim_preset == "standard"
        assert s.oidc_org_id_claim == ""
        assert s.oidc_roles_claim == ""
        assert s.feature_flags_rules_path == ""

    def test_from_env_parses_oidc_and_flag_fields(self, monkeypatch):
        monkeypatch.setenv("AUTH_MODE", " OIDC ")
        monkeypatch.setenv("OIDC_ISSUER_URL", " https://auth.acme.example ")
        monkeypatch.setenv("OIDC_CLIENT_ID", " studio-web ")
        monkeypatch.setenv("OIDC_AUDIENCE", " api://docling ")
        monkeypatch.setenv("OIDC_CLAIM_PRESET", " Zitadel ")
        monkeypatch.setenv("OIDC_ORG_ID_CLAIM", " tenant.id ")
        monkeypatch.setenv("OIDC_ROLES_CLAIM", " realm_access.roles ")
        monkeypatch.setenv("FEATURE_FLAGS_RULES_PATH", " /etc/docling/flags.json ")

        s = Settings.from_env()
        assert s.auth_mode == "oidc"
        assert s.oidc_issuer_url == "https://auth.acme.example"
        assert s.oidc_client_id == "studio-web"
        assert s.oidc_audience == "api://docling"
        assert s.oidc_claim_preset == "zitadel"
        assert s.oidc_org_id_claim == "tenant.id"
        assert s.oidc_roles_claim == "realm_access.roles"
        assert s.feature_flags_rules_path == "/etc/docling/flags.json"

    def test_empty_env_values_fall_back_to_defaults(self, monkeypatch):
        monkeypatch.setenv("AUTH_MODE", "")
        monkeypatch.setenv("OIDC_CLIENT_ID", "")
        monkeypatch.setenv("OIDC_CLAIM_PRESET", "")
        monkeypatch.delenv("OIDC_ISSUER_URL", raising=False)
        monkeypatch.delenv("FEATURE_FLAGS_RULES_PATH", raising=False)

        s = Settings.from_env()
        assert s.auth_mode == "disabled"
        assert s.oidc_client_id == "docling-studio"
        assert s.oidc_claim_preset == "standard"
        assert s.oidc_issuer_url == ""
        assert s.feature_flags_rules_path == ""

    def test_invalid_auth_mode_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="auth_mode must be"):
            Settings(auth_mode="saml")

    def test_oidc_mode_requires_non_empty_issuer_url(self):
        import pytest

        with pytest.raises(ValueError, match="oidc_issuer_url must not be empty"):
            Settings(auth_mode="oidc", oidc_issuer_url="")

        with pytest.raises(ValueError, match="oidc_issuer_url must not be empty"):
            Settings(auth_mode="oidc", oidc_issuer_url="   ")

        valid = Settings(auth_mode="oidc", oidc_issuer_url="https://idp.example.com")
        assert valid.auth_mode == "oidc"

    def test_fake_oidc_allows_empty_issuer_url(self):
        s = Settings(auth_mode="fake-oidc", oidc_issuer_url="")
        assert s.auth_mode == "fake-oidc"

    def test_invalid_claim_preset_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="oidc_claim_preset must be"):
            Settings(oidc_claim_preset="custom")

        valid = Settings(oidc_claim_preset="zitadel")
        assert valid.oidc_claim_preset == "zitadel"

    def test_promoted_feature_switch_env_vars(self, monkeypatch):
        monkeypatch.setenv("CHUNKING_ENABLED", "false")
        monkeypatch.setenv("INGESTION_ENABLED", "0")
        monkeypatch.setenv("GRAPH_VIEW_ENABLED", "no")
        monkeypatch.setenv("ANALYSIS_IMPORT_ENABLED", "off")
        monkeypatch.setenv("PASTE_IMAGE_ENABLED", "false")
        monkeypatch.setenv("ADMIN_CONFIG_WRITE_ENABLED", "false")
        monkeypatch.setenv("DISCLAIMER_BANNER_ENABLED", "true")

        s = Settings.from_env()
        assert s.chunking_enabled is False
        assert s.ingestion_enabled is False
        assert s.graph_view_enabled is False
        assert s.analysis_import_enabled is False
        assert s.paste_image_enabled is False
        assert s.admin_config_write_enabled is False
        assert s.disclaimer_banner_enabled is True


class TestGoogleDriveSettings:
    def test_defaults(self):
        s = Settings()
        assert s.google_drive_mode == "disabled"
        assert s.google_drive_enabled is False
        assert s.google_drive_client_id == ""
        assert s.google_drive_client_secret == ""
        assert s.google_drive_scopes == [
            "https://www.googleapis.com/auth/drive.readonly",
            "openid",
            "email",
            "profile",
        ]

    def test_from_env_parses_google_drive_settings(self, monkeypatch):
        monkeypatch.setenv("GOOGLE_DRIVE_MODE", " Google ")
        monkeypatch.setenv("GOOGLE_DRIVE_ENABLED", "true")
        monkeypatch.setenv("GOOGLE_DRIVE_CLIENT_ID", " client-123 ")
        monkeypatch.setenv("GOOGLE_DRIVE_CLIENT_SECRET", " secret-456 ")
        monkeypatch.setenv(
            "GOOGLE_DRIVE_SCOPES",
            "https://www.googleapis.com/auth/drive.readonly, openid",
        )

        s = Settings.from_env()
        assert s.google_drive_mode == "google"
        assert s.google_drive_enabled is True
        assert s.google_drive_client_id == "client-123"
        assert s.google_drive_client_secret == "secret-456"
        assert s.google_drive_scopes == [
            "https://www.googleapis.com/auth/drive.readonly",
            "openid",
        ]

    def test_invalid_google_drive_mode_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="google_drive_mode must be"):
            Settings(google_drive_mode="dropbox")

    def test_google_mode_requires_client_id_and_secret(self):
        import pytest

        with pytest.raises(ValueError, match="google_drive_client_id must not be empty"):
            Settings(google_drive_mode="google", google_drive_client_secret="secret")

        with pytest.raises(ValueError, match="google_drive_client_secret must not be empty"):
            Settings(google_drive_mode="google", google_drive_client_id="client")

        fake = Settings(google_drive_mode="fake")
        assert fake.google_drive_mode == "fake"
