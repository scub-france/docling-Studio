# Evaluation-time consistency rules for one instance.
# Returns { assertions = [{ assertion; message; }]; warnings = [ str ]; },
# the shape NixOS uses, so consumers can forward them as they are.
{ lib }:
{ name, config }:

let
  inherit (lib) hasPrefix elem filter concatStringsSep;
  cfg = config;
  lim = cfg.limits;
  out = cfg.outputs;
  prefix = "docling-studio.instances.${name}";

  # Every variable a typed option renders; extraEnv must not shadow them.
  managedEnv = builtins.attrValues (import ./feature-switches.nix) ++ [
    "DOCS_UI_STRATEGY"
    "MAX_PASTE_IMAGE_SIZE_MB"
    "FEATURE_FLAGS_RULES_PATH"
    "REASONING_MAX_ITERATIONS"
    "STORE_SECRET_KEY"
    "GOOGLE_DRIVE_MODE"
    "GOOGLE_DRIVE_ENABLED"
    "GOOGLE_DRIVE_CLIENT_ID"
    "GOOGLE_DRIVE_CLIENT_SECRET"
    "GOOGLE_DRIVE_SCOPES"
    "UPLOAD_DIR"
    "DB_PATH"
    "DEPLOYMENT_MODE"
    "APP_VERSION"
    "CONVERSION_ENGINE"
    "DEFAULT_TABLE_MODE"
    "DOCLING_SERVE_URL"
    "DOCLING_SERVE_API_KEY"
    "MAX_FILE_SIZE_MB"
    "NGINX_MAX_BODY_SIZE"
    "MAX_PAGE_COUNT"
    "RATE_LIMIT_RPM"
    "CONVERSION_TIMEOUT"
    "LOCK_TIMEOUT"
    "DOCUMENT_TIMEOUT"
    "MAX_CONCURRENT_ANALYSES"
    "BATCH_PAGE_SIZE"
    "ASK_MODE"
    "RAG_PIPELINE_ENABLED"
    "STUDIO_MODE_ENABLED"
    "ANALYSIS_EDITOR_ENABLED"
    "REASONING_ENABLED"
    "OLLAMA_HOST"
    "REASONING_MODEL_ID"
    "API_ALLOWED_HOSTS"
    "CORS_ORIGINS"
    "AUTH_MODE"
    "OIDC_ISSUER_URL"
    "OIDC_CLIENT_ID"
    "OIDC_AUDIENCE"
    "OIDC_CLAIM_PRESET"
    "OIDC_ORG_ID_CLAIM"
    "OIDC_ROLES_CLAIM"
    "MCP_ENABLED"
    "MCP_ALLOWED_HOSTS"
    "MCP_MAX_READ_TOKENS"
    "MCP_MAX_ROUNDS"
    "MCP_APPS_ENABLED"
    "MCP_CITATION_CARD"
    "MCP_STUDIO_BASE_URL"
    "MCP_AUTH_MODE"
    "MCP_RESOURCE_URL"
    "MCP_OIDC_ISSUER_URL"
    "MCP_OIDC_AUDIENCE"
    "MCP_REQUIRED_ROLE"
  ];
  shadowed = filter (e: elem (e.name or "") managedEnv) cfg.extraEnv;
  secretLooking = n: builtins.match ".*(PASSWORD|SECRET|API_KEY|TOKEN).*" n != null
    && builtins.match "MCP_MAX_READ_TOKENS" n == null;
  literalSecrets = filter (e: e ? value && secretLooking (e.name or "")) cfg.extraEnv;

  isHttpUrl = u: u != null && builtins.match "https?://[^/?#]+.*" u != null;
  # Mirrors validate_resource_url in document-parser/domain/mcp_config.py.
  isResourceUrl = u: u != null
    && builtins.match "[^?#@]*" u != null
    && (builtins.match "https://[^/]+(/.*)?" u != null
    || builtins.match "http://(localhost|127[.]0[.]0[.]1|[[]::1[]])(:[0-9]+)?(/.*)?" u != null);

  # "127.0.0.1:*" -> "127.0.0.1", "[::1]:*" -> "[::1]", "*" -> "*"
  hostOf = entry:
    if hasPrefix "[" entry then builtins.head (builtins.match "([[][^]]*[]]).*" entry)
    else builtins.head (lib.splitString ":" entry);
  isLoopback = entry: elem (hostOf entry) [ "127.0.0.1" "localhost" "[::1]" ];
  exposedHosts = filter (h: !isLoopback h) cfg.mcp.allowedHosts;

  bodyMb = out.requestBodyLimitMb;

  # The Host header clients send to MCP_RESOURCE_URL: "host" or "host:port".
  # The MCP SDK matches it exactly, or "host:*" when a port is present
  # (mcp/server/transport_security.py), so "host:*" alone never matches port 443.
  resourceAuthority =
    let
      m =
        if cfg.mcp.auth.resourceUrl == null then null
        else builtins.match "https?://([^]/:[]+|[[][^]]*[]])(:([0-9]+))?(/.*)?" cfg.mcp.auth.resourceUrl;
    in
    if m == null then null else {
      host = builtins.elemAt m 0;
      port = builtins.elemAt m 2;
    };
  resourceHostAllowed =
    resourceAuthority == null
    || elem "*" cfg.mcp.allowedHosts
    || (if resourceAuthority.port == null
    then elem resourceAuthority.host cfg.mcp.allowedHosts
    else elem "${resourceAuthority.host}:${resourceAuthority.port}" cfg.mcp.allowedHosts
    || elem "${resourceAuthority.host}:*" cfg.mcp.allowedHosts);
  resourceHostHint =
    if resourceAuthority == null then ""
    else if resourceAuthority.port == null then resourceAuthority.host
    else "${resourceAuthority.host}:${resourceAuthority.port}";
in
{
  assertions = [
    {
      assertion = lim.maxUploadMb == 0 || bodyMb == 0 || bodyMb >= lim.maxUploadMb;
      message = "${prefix}: the request body limit (${toString bodyMb} MiB, NGINX_MAX_BODY_SIZE) is below limits.maxUploadMb (${toString lim.maxUploadMb} MiB): nginx would reject uploads the backend accepts.";
    }
    {
      assertion = lim.maxUploadMb != 0 || bodyMb == 0;
      message = "${prefix}: limits.maxUploadMb = 0 (unlimited) but the request body limit is ${toString bodyMb} MiB: nginx would be the real limit. Set limits.requestBodyLimitMb = 0 or a finite maxUploadMb.";
    }
    {
      assertion = lim.documentTimeoutSeconds < lim.lockTimeoutSeconds
        && lim.lockTimeoutSeconds < lim.conversionTimeoutSeconds;
      message = "${prefix}: timeouts must satisfy documentTimeoutSeconds (${toString lim.documentTimeoutSeconds}) < lockTimeoutSeconds (${toString lim.lockTimeoutSeconds}) < conversionTimeoutSeconds (${toString lim.conversionTimeoutSeconds}); the backend refuses to start otherwise.";
    }
    {
      assertion = cfg.conversion.engine != "remote" || cfg.conversion.doclingServeUrl != null;
      message = "${prefix}: conversion.engine = \"remote\" needs a Docling Serve: set conversion.doclingServeUrl, or enable docling-studio.doclingServe to run one in the cluster (the backend would otherwise fall back to http://localhost:5001, where nothing listens in this pod, and every conversion would fail).";
    }
    {
      assertion = lim.maxPasteImageMb == 0 || bodyMb == 0 || bodyMb >= lim.maxPasteImageMb;
      message = "${prefix}: limits.maxPasteImageMb (${toString lim.maxPasteImageMb} MiB) is above the request body limit (${toString bodyMb} MiB): nginx would reject pasted images the backend accepts.";
    }
    {
      assertion = cfg.googleDrive.mode != "google"
        || (cfg.googleDrive.clientId != null && cfg.googleDrive.clientSecretSecretRef != null && cfg.storeSecretKeySecretRef != null);
      message = "${prefix}: googleDrive.mode = \"google\" requires googleDrive.clientId, googleDrive.clientSecretSecretRef and storeSecretKeySecretRef (Drive tokens are sealed with STORE_SECRET_KEY).";
    }
    {
      assertion = cfg.featureFlags.rules == null || builtins.isAttrs (cfg.featureFlags.rules.flags or null);
      message = "${prefix}: featureFlags.rules must have a `flags` attribute set ({ flags.<key> = { default; rules = [ ... ]; }; }).";
    }
    {
      assertion = cfg.featureFlags.rules == null || cfg.featureFlags.rulesPath == null;
      message = "${prefix}: set featureFlags.rules or featureFlags.rulesPath, not both.";
    }
    {
      assertion = cfg.features.ragPipeline || cfg.features.studioMode;
      message = "${prefix}: at least one of features.ragPipeline / features.studioMode must be true.";
    }
    {
      assertion = cfg.auth.mode != "oidc" || isHttpUrl cfg.auth.issuer;
      message = "${prefix}: auth.mode = \"oidc\" requires auth.issuer (an http(s) URL).";
    }
    {
      assertion = cfg.auth.mode != "fake-oidc" || cfg.auth.allowFakeOidc;
      message = "${prefix}: auth.mode = \"fake-oidc\" accepts unsigned tokens and is for development only; set auth.allowFakeOidc = true to use it.";
    }
    {
      assertion = !cfg.mcp.enable || cfg.mcp.allowedHosts != [ ];
      message = "${prefix}: mcp.allowedHosts must not be empty when MCP is enabled.";
    }
    {
      assertion = cfg.mcp.auth.mode != "oidc" || isResourceUrl cfg.mcp.auth.resourceUrl;
      message = "${prefix}: mcp.auth.mode = \"oidc\" requires mcp.auth.resourceUrl, an absolute https URL with no query, fragment or credentials (http only for localhost), e.g. https://studio.example.com/mcp.";
    }
    {
      assertion = cfg.mcp.auth.mode != "oidc" || isHttpUrl cfg.mcp.auth.issuer;
      message = "${prefix}: mcp.auth.mode = \"oidc\" requires an issuer: set mcp.auth.issuer or auth.issuer.";
    }
    {
      assertion = !cfg.mcp.enable || cfg.mcp.auth.mode != "oidc" || resourceHostAllowed;
      message = "${prefix}: mcp.allowedHosts does not accept \"${resourceHostHint}\", the host of mcp.auth.resourceUrl: /mcp would answer 421 to every valid token. Add \"${resourceHostHint}\" (exactly; \"host:*\" does not match a request without a port).";
    }
    {
      assertion = cfg.mcp.auth.audience == null || cfg.mcp.auth.audienceSecretRef == null;
      message = "${prefix}: set mcp.auth.audience or mcp.auth.audienceSecretRef, not both.";
    }
    {
      assertion = shadowed == [ ];
      message = "${prefix}: extraEnv sets ${concatStringsSep ", " (map (e: e.name) shadowed)}, which typed options manage; use the option instead.";
    }
    {
      assertion = literalSecrets == [ ];
      message = "${prefix}: extraEnv puts ${concatStringsSep ", " (map (e: e.name) literalSecrets)} in plain text; use valueFrom.secretKeyRef.";
    }
  ];

  warnings =
    lib.optional (cfg.googleDrive.mode == "fake")
      "${prefix}: googleDrive.mode = \"fake\" is an in-memory Drive fixture for development, not a real integration."
    ++ lib.optional (cfg.googleDrive.mode == "disabled" && cfg.googleDrive.enable)
      "${prefix}: googleDrive.enable has no effect while googleDrive.mode = \"disabled\"."
    ++
    lib.optional (cfg.mcp.enable && cfg.mcp.auth.mode == "none" && exposedHosts != [ ])
      "${prefix}: /mcp is unauthenticated (mcp.auth.mode = \"none\") but mcp.allowedHosts accepts non-loopback hosts (${concatStringsSep ", " exposedHosts}). Anyone who reaches it reads every document: put an authenticating proxy in front of /mcp or set mcp.auth.mode = \"oidc\"."
    ++ lib.optional (cfg.mcp.auth.mode == "oidc" && !cfg.mcp.enable)
      "${prefix}: mcp.auth is configured but mcp.enable = false; it has no effect."
    ++ lib.optional (cfg.limits.batchPageSize > 0 && cfg.conversion.engine == "remote")
      "${prefix}: limits.batchPageSize only applies to the local engine."
    ++ lib.optional (lim.maxUploadMb > 0 && bodyMb == lim.maxUploadMb)
      "${prefix}: the request body limit equals limits.maxUploadMb; a file of exactly that size will be rejected by nginx (multipart overhead). Keep some requestBodyHeadroomMb.";
}
