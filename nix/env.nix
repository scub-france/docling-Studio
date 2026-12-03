# Instance config -> Kubernetes EnvVar list. Pure: no pkgs, no kubenix.
#
# Paths and limits are always rendered (they are the deployment contract);
# optional integrations (auth, MCP auth, reasoning, ...) only when set, so the
# list also works on images that predate those variables.
{ lib }:
cfg:

let
  inherit (lib) optional optionals concatStringsSep boolToString;

  plain = name: value: { inherit name; value = toString value; };
  bool = name: value: { inherit name; value = boolToString value; };
  secret = name: ref: { inherit name; valueFrom.secretKeyRef = { inherit (ref) name key; }; };
  ifSet = name: value: optional (value != null) (plain name value);

  lim = cfg.limits;
  inherit (cfg) auth mcp;
in
# Storage: fixed paths, mounted from the PVC.
[
  (plain "UPLOAD_DIR" "/app/uploads")
  (plain "DB_PATH" "/app/data/docling_studio.db")
  (plain "DEPLOYMENT_MODE" cfg.deploymentMode)
]
++ ifSet "APP_VERSION" cfg.appVersion

# Conversion
++ [
  (plain "CONVERSION_ENGINE" cfg.conversion.engine)
  (plain "DEFAULT_TABLE_MODE" cfg.conversion.tableMode)
]
++ ifSet "DOCLING_SERVE_URL" cfg.conversion.doclingServeUrl
++ optional (cfg.conversion.apiKeySecretRef != null)
  (secret "DOCLING_SERVE_API_KEY" cfg.conversion.apiKeySecretRef)

# Limits
++ [
  (plain "MAX_FILE_SIZE_MB" lim.maxUploadMb)
  (plain "NGINX_MAX_BODY_SIZE" cfg.outputs.nginxMaxBodySize)
  (plain "MAX_PAGE_COUNT" lim.maxPageCount)
  (plain "RATE_LIMIT_RPM" lim.rateLimitRpm)
  (plain "CONVERSION_TIMEOUT" lim.conversionTimeoutSeconds)
  (plain "LOCK_TIMEOUT" lim.lockTimeoutSeconds)
  (plain "DOCUMENT_TIMEOUT" lim.documentTimeoutSeconds)
  (plain "MAX_CONCURRENT_ANALYSES" lim.maxConcurrentAnalyses)
  (plain "BATCH_PAGE_SIZE" lim.batchPageSize)
]

# UI and feature switches
++ [
  (plain "ASK_MODE" cfg.askMode)
  (bool "RAG_PIPELINE_ENABLED" cfg.features.ragPipeline)
  (bool "STUDIO_MODE_ENABLED" cfg.features.studioMode)
  (bool "ANALYSIS_EDITOR_ENABLED" cfg.analysisEditor)
  (plain "DOCS_UI_STRATEGY" cfg.docsUiStrategy)
  (plain "MAX_PASTE_IMAGE_SIZE_MB" lim.maxPasteImageMb)
]
++ lib.concatLists (lib.mapAttrsToList
  (opt: env: optional (cfg.features.${opt} != null) (bool env cfg.features.${opt}))
  (import ./feature-switches.nix))
++ ifSet "FEATURE_FLAGS_RULES_PATH" cfg.outputs.featureFlagsRulesPath
++ optionals cfg.reasoning.enable (
  [ (bool "REASONING_ENABLED" true) ]
  ++ ifSet "OLLAMA_HOST" cfg.reasoning.ollamaHost
  ++ ifSet "REASONING_MODEL_ID" cfg.reasoning.modelId
  ++ ifSet "REASONING_MAX_ITERATIONS" cfg.reasoning.maxIterations
)

# HTTP surface
++ optional (cfg.apiAllowedHosts != [ ]) (plain "API_ALLOWED_HOSTS" (concatStringsSep "," cfg.apiAllowedHosts))
++ optional (cfg.corsOrigins != null) (plain "CORS_ORIGINS" (concatStringsSep "," cfg.corsOrigins))

# App authentication. The claim preset and overrides also tell /mcp where the
# roles are (MCP_REQUIRED_ROLE), so they render when either side uses OIDC;
# the app reads a single OIDC_CLAIM_PRESET, hence one set of options.
++ optionals (auth.mode != "disabled") (
  [ (plain "AUTH_MODE" auth.mode) ]
  ++ ifSet "OIDC_ISSUER_URL" auth.issuer
  ++ ifSet "OIDC_CLIENT_ID" auth.clientId
  ++ ifSet "OIDC_AUDIENCE" auth.audience
)
++ optionals (auth.mode != "disabled" || (mcp.enable && mcp.auth.mode == "oidc")) (
  [ (plain "OIDC_CLAIM_PRESET" auth.claimPreset) ]
  ++ ifSet "OIDC_ORG_ID_CLAIM" auth.orgIdClaim
  ++ ifSet "OIDC_ROLES_CLAIM" auth.rolesClaim
)

# MCP
++ [ (bool "MCP_ENABLED" mcp.enable) ]
++ optionals mcp.enable (
  [
    (plain "MCP_ALLOWED_HOSTS" (concatStringsSep "," mcp.allowedHosts))
    (plain "MCP_MAX_READ_TOKENS" lim.mcp.maxReadTokens)
    (plain "MCP_MAX_ROUNDS" lim.mcp.maxRounds)
    (bool "MCP_APPS_ENABLED" mcp.appsEnabled)
    (bool "MCP_CITATION_CARD" mcp.citationCard)
  ]
  ++ ifSet "MCP_STUDIO_BASE_URL" mcp.studioBaseUrl
  ++ optionals (mcp.auth.mode == "oidc") (
    [ (plain "MCP_AUTH_MODE" "oidc") ]
    ++ ifSet "MCP_RESOURCE_URL" mcp.auth.resourceUrl
    ++ ifSet "MCP_OIDC_ISSUER_URL" mcp.auth.issuer
    ++ ifSet "MCP_OIDC_AUDIENCE" mcp.auth.audience
    ++ optional (mcp.auth.audienceSecretRef != null) (secret "MCP_OIDC_AUDIENCE" mcp.auth.audienceSecretRef)
    ++ ifSet "MCP_REQUIRED_ROLE" mcp.auth.requiredRole
  )
)

# Credential sealing and Google Drive
++ optional (cfg.storeSecretKeySecretRef != null) (secret "STORE_SECRET_KEY" cfg.storeSecretKeySecretRef)
++ optionals (cfg.googleDrive.mode != "disabled") (
  [
    (plain "GOOGLE_DRIVE_MODE" cfg.googleDrive.mode)
    (bool "GOOGLE_DRIVE_ENABLED" cfg.googleDrive.enable)
  ]
  ++ ifSet "GOOGLE_DRIVE_CLIENT_ID" cfg.googleDrive.clientId
  ++ optional (cfg.googleDrive.clientSecretSecretRef != null)
    (secret "GOOGLE_DRIVE_CLIENT_SECRET" cfg.googleDrive.clientSecretSecretRef)
  ++ optional (cfg.googleDrive.scopes != null) (plain "GOOGLE_DRIVE_SCOPES" (concatStringsSep "," cfg.googleDrive.scopes))
)

++ cfg.extraEnv
