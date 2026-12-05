# Evaluation tests for the kubenix module and the pure lib, run by
# `nix flake check`. Each case is { expr; expected; } (lib.runTests); the
# check derivation fails evaluation with the list of mismatches.
{ lib, pkgs, dsLib, kubenixModule, evalKubenix }:

let
  inherit (lib) filter head hasInfix any;

  examples = import ./examples.nix;

  render = config: (evalKubenix {
    module = { kubenix, ... }: {
      imports = [ kubenix.modules.k8s kubenixModule ];
      kubenix.project = "docling-studio-example";
      docling-studio = config;
    };
  }).config;

  objects = config: (render config).kubernetes.generated.items;
  ofKind = kind: config: filter (o: o.kind == kind) (objects config);
  deployment = config: head (ofKind "Deployment" config);
  container = config: head (deployment config).spec.template.spec.containers;
  envMap = config: builtins.listToAttrs (map
    (e: { inherit (e) name; value = e.value or e.valueFrom; })
    (container config).env);

  # True when evaluating `x` deeply fails (assertion throw or type error).
  fails = x: !(builtins.tryEval (builtins.deepSeq x x)).success;

  # Failed assertion messages of one instance, through the pure lib.
  failedFor = settings: (dsLib.evalInstance { name = "t"; inherit settings; }).outputs.failedAssertions;
  rejects = needle: settings: any (hasInfix needle) (failedFor settings);
  warningsFor = settings: (dsLib.evalInstance { name = "t"; inherit settings; }).outputs.warnings;

  remote = { conversion.doclingServeUrl = "http://docling-serve:5001"; };
  mcpOidc = remote // {
    auth.issuer = "https://auth.example.com";
    mcp.allowedHosts = [ "studio.example.com" ];
    mcp.auth = { mode = "oidc"; resourceUrl = "https://studio.example.com/mcp"; };
  };

  inherit (examples) minimal oidc limits serve;
  serveRendered = render serve;
  serveDeployment = head (filter (o: o.metadata.name == "docling-serve") (ofKind "Deployment" serve));
  serveContainer = head serveDeployment.spec.template.spec.containers;
  serveEnv = builtins.listToAttrs (map (e: { inherit (e) name; value = e.value or e.valueFrom; }) serveContainer.env);
  envOf = config: instName: builtins.listToAttrs (map
    (e: { inherit (e) name; value = e.value or e.valueFrom; })
    (render config).docling-studio.instances.${instName}.outputs.env);
  oidcInst = (render oidc).docling-studio.instances.main;

  cases = {
    # --- minimal -----------------------------------------------------------
    testMinimalKinds = {
      expr = map (o: o.kind) (objects minimal);
      expected = [ "Namespace" "Deployment" "PersistentVolumeClaim" "Service" ];
    };
    testMinimalNames = {
      expr = map (o: "${o.metadata.namespace or ""}/${o.metadata.name}") (objects minimal);
      expected = [ "/docling-studio" "docling-studio/docling-main" "docling-studio/docling-main-data" "docling-studio/docling-main" ];
    };
    testMinimalImage = {
      expr = (container minimal).image;
      expected = "ghcr.io/scub-france/docling-studio:latest-remote";
    };
    testMinimalLimitsEnv = {
      expr = with envMap minimal; [ MAX_FILE_SIZE_MB NGINX_MAX_BODY_SIZE CONVERSION_TIMEOUT MCP_ENABLED MCP_ALLOWED_HOSTS ];
      expected = [ "50" "60M" "900" "true" "127.0.0.1:*,localhost:*,[::1]:*" ];
    };
    testMinimalNoAuthEnv = {
      expr = builtins.filter (n: hasInfix "AUTH" n || hasInfix "OIDC" n) (builtins.attrNames (envMap minimal));
      expected = [ ];
    };
    testMinimalProbes = {
      expr = with container minimal; [ readinessProbe.httpGet.path livenessProbe.httpGet.port startupProbe.httpGet.path ];
      expected = [ "/api/health" "http" "/api/health" ];
    };
    testMinimalService = {
      expr = with (head (ofKind "Service" minimal)).spec; [ type (head ports).port (head ports).targetPort selector.app ];
      expected = [ "ClusterIP" 80 "http" "docling-main" ];
    };
    testMinimalSecurityContext = {
      expr = with (container minimal).securityContext; [ allowPrivilegeEscalation capabilities.drop ];
      expected = [ false [ "ALL" ] ];
    };
    testMinimalOutputs = {
      expr = with (render minimal).docling-studio.instances.main.outputs;
        [ serviceName serviceHost servicePort maxUploadBytes requestBodyLimitBytes selfAuthenticatedPaths ];
      expected = [ "docling-main" "docling-main.docling-studio.svc.cluster.local" 80 52428800 62914560 [ ] ];
    };

    # --- oidc + MCP auth --------------------------------------------------
    testOidcEnv = {
      expr = with envMap oidc; [
        AUTH_MODE
        OIDC_ISSUER_URL
        OIDC_CLAIM_PRESET
        MCP_AUTH_MODE
        MCP_RESOURCE_URL
        MCP_OIDC_ISSUER_URL
        MCP_OIDC_AUDIENCE
        MCP_REQUIRED_ROLE
        MCP_ALLOWED_HOSTS
        MCP_STUDIO_BASE_URL
        DOCLING_SERVE_API_KEY
      ];
      expected = [
        "oidc"
        "https://auth.example.com"
        "zitadel"
        "oidc"
        "https://studio.example.com/mcp"
        "https://auth.example.com"
        { secretKeyRef = { name = "docling-studio"; key = "mcp-audience"; }; }
        "mcp"
        "studio.example.com,127.0.0.1:*,localhost:*,[::1]:*"
        "https://studio.example.com"
        { secretKeyRef = { name = "docling-studio"; key = "docling-serve-api-key"; }; }
      ];
    };
    testOidcDriveEnv = {
      expr = with envMap oidc; [
        STORE_SECRET_KEY
        GOOGLE_DRIVE_MODE
        GOOGLE_DRIVE_ENABLED
        GOOGLE_DRIVE_CLIENT_ID
        GOOGLE_DRIVE_CLIENT_SECRET
        GRAPH_VIEW_ENABLED
        FEATURE_FLAGS_RULES_PATH
        DOCS_UI_STRATEGY
        MAX_PASTE_IMAGE_SIZE_MB
      ];
      expected = [
        { secretKeyRef = { name = "docling-studio"; key = "store-secret-key"; }; }
        "google"
        "true"
        "1234567890-example.apps.googleusercontent.com"
        { secretKeyRef = { name = "docling-studio"; key = "google-drive-client-secret"; }; }
        "false"
        "/etc/docling-studio/feature-flags/rules.json"
        "unified"
        "10"
      ];
    };
    testOidcFeatureFlagsConfigMap = {
      expr = with head (ofKind "ConfigMap" oidc); [ metadata.name (builtins.fromJSON data."rules.json").flags."integrations.google_drive".default ];
      expected = [ "docling-main-feature-flags" false ];
    };
    testOidcFeatureFlagsMounted = {
      expr = [
        (lib.last (container oidc).volumeMounts)
        (lib.last (deployment oidc).spec.template.spec.volumes).configMap.name
      ];
      expected = [
        { name = "feature-flags"; mountPath = "/etc/docling-studio/feature-flags"; readOnly = true; }
        "docling-main-feature-flags"
      ];
    };
    testMinimalOmitsOptionalSwitches = {
      expr = builtins.filter (n: lib.hasPrefix "GOOGLE_" n || n == "STORE_SECRET_KEY" || n == "CHUNKING_ENABLED" || n == "FEATURE_FLAGS_RULES_PATH")
        (builtins.attrNames (envMap minimal));
      expected = [ ];
    };
    testOidcBypassPaths = {
      expr = oidcInst.outputs.selfAuthenticatedPaths;
      expected = [ "/mcp" "/.well-known/oauth-protected-resource" "/.well-known/oauth-authorization-server" ];
    };
    testOidcNoWarnings = {
      expr = (render oidc).docling-studio.warnings;
      expected = [ ];
    };

    # --- limits -------------------------------------------------------------
    testLimitsEnv = {
      expr = with envMap limits; [
        MAX_FILE_SIZE_MB
        NGINX_MAX_BODY_SIZE
        MAX_PAGE_COUNT
        RATE_LIMIT_RPM
        CONVERSION_TIMEOUT
        LOCK_TIMEOUT
        DOCUMENT_TIMEOUT
        MAX_CONCURRENT_ANALYSES
        BATCH_PAGE_SIZE
        MCP_MAX_READ_TOKENS
        MCP_MAX_ROUNDS
        CONVERSION_ENGINE
      ];
      expected = [ "200" "220M" "500" "0" "1800" "600" "300" "1" "10" "8000" "8" "local" ];
    };
    testLimitsBytes = {
      expr = with (render limits).docling-studio.instances.big.outputs; [ requestBodyLimitBytes proxyTimeoutSeconds ];
      expected = [ (220 * 1048576) 1800 ];
    };
    testLimitsResources = {
      expr = (container limits).resources.limits.memory;
      expected = "8Gi";
    };
    testLimitsImageFollowsEngine = {
      expr = (container limits).image;
      expected = "ghcr.io/scub-france/docling-studio:latest-local";
    };
    testUnlimitedUpload = {
      expr = with (dsLib.evalInstance { settings = remote // { limits.maxUploadMb = 0; }; }).outputs;
        [ nginxMaxBodySize requestBodyLimitBytes failedAssertions ];
      expected = [ "0" 0 [ ] ];
    };

    # --- pure lib -----------------------------------------------------------
    testEnvAttrsFor = {
      expr = with dsLib.envAttrsFor { settings = lib.recursiveUpdate remote { conversion.apiKeySecretRef = { name = "s"; key = "k"; }; }; };
        [ plain.NGINX_MAX_BODY_SIZE plain.DOCLING_SERVE_URL secrets.DOCLING_SERVE_API_KEY ];
      expected = [ "60M" "http://docling-serve:5001" { name = "s"; key = "k"; } ];
    };
    testEnvForMatchesKubenix = {
      expr = dsLib.envFor { name = "main"; settings = minimal.instances.main; };
      expected = (container minimal).env;
    };

    # --- the consumer can extend the instance submodule -------------------
    testConsumerExtension = {
      expr = (evalKubenix {
        module = { kubenix, lib, ... }: {
          imports = [ kubenix.modules.k8s kubenixModule ];
          options.docling-studio.instances = lib.mkOption {
            type = lib.types.attrsOf (lib.types.submodule {
              options.publicHost = lib.mkOption { type = lib.types.str; };
            });
          };
          config.docling-studio = lib.recursiveUpdate minimal { instances.main.publicHost = "studio.example.com"; };
        };
      }).config.docling-studio.instances.main.publicHost;
      expected = "studio.example.com";
    };

    # --- invalid combinations fail evaluation -----------------------------
    testRendersFailOnAssertion = {
      expr = fails (objects { enable = true; instances.main = { }; });
      expected = true;
    };
    testRejectsRemoteWithoutUrl = { expr = rejects "needs a Docling Serve" { }; expected = true; };
    testRendersFailRemoteWithoutServe = {
      expr = fails (objects { enable = true; instances.main = { }; doclingServe.enable = false; });
      expected = true;
    };

    # --- Docling Serve --------------------------------------------------------
    testServeObjects = {
      expr = map (o: "${o.kind}/${o.metadata.name}") (filter (o: lib.hasPrefix "docling-serve" o.metadata.name) (objects serve));
      expected = [ "Deployment/docling-serve" "Service/docling-serve" ];
    };
    testServeImageMatchesCompose = {
      expr = hasInfix "image: ${serveContainer.image}\n" (builtins.readFile ../docker-compose.yml);
      expected = true;
    };
    testServeImageAndPort = {
      expr = with serveContainer; [ image (head ports).containerPort ];
      expected = [ "quay.io/docling-project/docling-serve-cpu:v1.37.0" 5001 ];
    };
    testServeDerivedEnv = {
      expr = with serveEnv; [
        DOCLING_SERVE_MAX_SYNC_WAIT
        DOCLING_SERVE_MAX_DOCUMENT_TIMEOUT
        DOCLING_SERVE_MAX_FILE_SIZE
        DOCLING_SERVE_MAX_NUM_PAGES
        DOCLING_SERVE_ENG_LOC_NUM_WORKERS
        DOCLING_SERVE_API_KEY
      ];
      expected = [
        "1800"
        "1800"
        (toString (100 * 1048576))
        "400"
        "2"
        { secretKeyRef = { name = "docling-serve"; key = "api-key"; }; }
      ];
    };
    testServeConsumers = {
      expr = serveRendered.docling-studio.doclingServe.outputs.consumers;
      expected = [ "main" "staging" ];
    };
    testServeInstancesUseIt = {
      expr = map (n: (envOf serve n).DOCLING_SERVE_URL or null) [ "main" "staging" "lab" ];
      expected = [ "http://docling-serve.docling-studio.svc.cluster.local:5001" "http://docling-serve.docling-studio.svc.cluster.local:5001" null ];
    };
    testServeApiKeyOnStudio = {
      expr = (envOf serve "main").DOCLING_SERVE_API_KEY;
      expected = { secretKeyRef = { name = "docling-serve"; key = "api-key"; }; };
    };
    testServeProbes = {
      expr = with serveContainer; [
        (hasInfix "/v1/convert/file" (lib.last startupProbe.exec.command))
        (hasInfix "status=(200|400|405|422)" (lib.last readinessProbe.exec.command))
        (hasInfix "X-Api-Key" (lib.last readinessProbe.exec.command))
        startupProbe.failureThreshold
        livenessProbe.httpGet.path
      ];
      expected = [ true true true 60 "/livez" ];
    };
    testServePodPlacement = {
      expr = with serveDeployment.spec.template.spec; [ nodeSelector securityContext.runAsNonRoot ];
      expected = [{ "kubernetes.io/arch" = "amd64"; } true];
    };
    testServeUnlimitedUploadUnsetsMaxFileSize = {
      expr = serveEnv ? DOCLING_SERVE_MAX_FILE_SIZE && !((builtins.listToAttrs (map (e: { inherit (e) name; value = e.value or null; })
        (render (lib.recursiveUpdate serve { instances.staging.limits.maxUploadMb = 0; })).docling-studio.doclingServe.outputs.env)) ? DOCLING_SERVE_MAX_FILE_SIZE);
      expected = true;
    };
    testServeRejectsShortSyncWait = {
      expr = fails (objects (lib.recursiveUpdate serve { doclingServe.maxSyncWaitSeconds = 120; }));
      expected = true;
    };
    testServeWarnsWhenUnused = {
      expr = (render { enable = true; doclingServe.enable = true; instances.lab.conversion.engine = "local"; }).docling-studio.warnings;
      expected = [ "docling-studio.doclingServe is enabled but no instance uses it (they need conversion.engine = \"remote\" and no conversion.doclingServeUrl)." ];
    };
    testExplicitUrlBypassesServe = {
      expr = (render (lib.recursiveUpdate serve { instances.staging.conversion.doclingServeUrl = "http://other:5001"; })).docling-studio.doclingServe.outputs.consumers;
      expected = [ "main" ];
    };

    # --- hosts, CORS and Serve overrides ------------------------------------
    testApiHostsAndCorsEnv = {
      expr = let e = (dsLib.envAttrsFor { settings = remote // {
        apiAllowedHosts = [ "studio.example.com" "studio.internal" ];
        corsOrigins = [ "https://studio.example.com" ];
      }; }).plain; in [ e.API_ALLOWED_HOSTS e.CORS_ORIGINS ];
      expected = [ "studio.example.com,studio.internal" "https://studio.example.com" ];
    };
    testNoApiHostsNoCorsByDefault = {
      expr = let e = (dsLib.envAttrsFor { settings = remote; }).plain; in [ (e ? API_ALLOWED_HOSTS) (e ? CORS_ORIGINS) ];
      expected = [ false false ];
    };
    testServeOverrides = {
      expr =
        let
          cfg = lib.recursiveUpdate serve {
            doclingServe = {
              ompNumThreads = 2;
              resources = { requests = { cpu = "1"; memory = "2Gi"; }; limits = { cpu = "4"; memory = "8Gi"; }; };
              nodeSelector."kubernetes.io/hostname" = "worker-1";
            };
          };
          dep = head (filter (o: o.metadata.name == "docling-serve") (ofKind "Deployment" cfg));
          c = head dep.spec.template.spec.containers;
          env = builtins.listToAttrs (map (e: { inherit (e) name; value = e.value or e.valueFrom; }) c.env);
        in [ env.OMP_NUM_THREADS c.resources.limits dep.spec.template.spec.nodeSelector."kubernetes.io/hostname" ];
      expected = [ "2" { cpu = "4"; memory = "8Gi"; } "worker-1" ];
    };
    testServeOmitsOmpByDefault = {
      expr = serveEnv ? OMP_NUM_THREADS;
      expected = false;
    };

    # --- claim preset follows MCP OAuth even with app auth disabled ----------
    testClaimPresetForMcpOnly = {
      expr = let e = (dsLib.envAttrsFor { settings = lib.recursiveUpdate mcpOidc { auth = { claimPreset = "zitadel"; rolesClaim = "roles"; }; }; }).plain; in
        [ (e.AUTH_MODE or null) e.OIDC_CLAIM_PRESET e.OIDC_ROLES_CLAIM e.MCP_AUTH_MODE ];
      expected = [ null "zitadel" "roles" "oidc" ];
    };
    testNoClaimPresetWithoutOidc = {
      expr = (dsLib.envAttrsFor { settings = remote; }).plain ? OIDC_CLAIM_PRESET;
      expected = false;
    };
    testRejectsBodyBelowUpload = {
      expr = rejects "is below limits.maxUploadMb" (remote // { limits = { maxUploadMb = 100; requestBodyLimitMb = 50; }; });
      expected = true;
    };
    testRejectsFiniteBodyWithUnlimitedUpload = {
      expr = rejects "nginx would be the real limit" (remote // { limits = { maxUploadMb = 0; requestBodyLimitMb = 50; }; });
      expected = true;
    };
    testRejectsTimeoutCascade = {
      expr = rejects "timeouts must satisfy" (remote // { limits.conversionTimeoutSeconds = 300; });
      expected = true;
    };
    testRejectsOidcWithoutIssuer = { expr = rejects "auth.mode = \"oidc\" requires auth.issuer" (remote // { auth.mode = "oidc"; }); expected = true; };
    testRejectsFakeOidc = { expr = rejects "development only" (remote // { auth.mode = "fake-oidc"; }); expected = true; };
    testAllowsFakeOidcWithFlag = { expr = failedFor (remote // { auth = { mode = "fake-oidc"; allowFakeOidc = true; }; }); expected = [ ]; };
    testRejectsMcpOidcWithoutResource = {
      expr = rejects "requires mcp.auth.resourceUrl" (remote // { auth.issuer = "https://auth.example.com"; mcp.auth.mode = "oidc"; });
      expected = true;
    };
    testRejectsMcpOidcHttpResource = {
      expr = rejects "requires mcp.auth.resourceUrl" (lib.recursiveUpdate mcpOidc { mcp.auth.resourceUrl = "http://studio.example.com/mcp"; });
      expected = true;
    };
    testAcceptsMcpOidcLoopbackHttp = {
      expr = failedFor (lib.recursiveUpdate mcpOidc { mcp.allowedHosts = [ "localhost:*" ]; mcp.auth.resourceUrl = "http://localhost:3000/mcp"; });
      expected = [ ];
    };
    testRejectsMcpOidcWithoutIssuer = {
      expr = rejects "requires an issuer" (lib.recursiveUpdate mcpOidc { auth.issuer = null; });
      expected = true;
    };
    testMcpIssuerOverride = {
      expr = (dsLib.envAttrsFor { settings = lib.recursiveUpdate mcpOidc { auth.issuer = null; mcp.auth.issuer = "https://idp.example.org"; }; }).plain.MCP_OIDC_ISSUER_URL;
      expected = "https://idp.example.org";
    };
    testRejectsResourceHostNotAllowed = {
      expr = rejects "would answer 421" (lib.recursiveUpdate mcpOidc { mcp.allowedHosts = [ "studio.example.com:*" ]; });
      expected = true;
    };
    testAcceptsResourceHostWithPortWildcard = {
      expr = failedFor (lib.recursiveUpdate mcpOidc { mcp.allowedHosts = [ "studio.example.com:*" ]; mcp.auth.resourceUrl = "https://studio.example.com:8443/mcp"; });
      expected = [ ];
    };
    testRejectsBothAudiences = {
      expr = rejects "not both" (lib.recursiveUpdate mcpOidc { mcp.auth = { audience = "a"; audienceSecretRef = { name = "s"; key = "k"; }; }; });
      expected = true;
    };
    testRejectsShadowedEnv = {
      expr = rejects "typed options manage" (remote // { extraEnv = [{ name = "MAX_FILE_SIZE_MB"; value = "1"; }]; });
      expected = true;
    };
    testRejectsLiteralSecret = {
      expr = rejects "plain text" (remote // { extraEnv = [{ name = "STORE_SECRET_KEY"; value = "x"; }]; });
      expected = true;
    };
    testRejectsDriveWithoutSecrets = {
      expr = rejects "requires googleDrive.clientId" (remote // { googleDrive = { mode = "google"; clientId = "x"; }; });
      expected = true;
    };
    testRejectsPasteAboveBody = {
      expr = rejects "maxPasteImageMb" (remote // { limits = { maxUploadMb = 5; requestBodyHeadroomMb = 1; maxPasteImageMb = 10; }; });
      expected = true;
    };
    testRejectsRulesWithoutFlags = {
      expr = rejects "must have a `flags`" (remote // { featureFlags.rules = { foo = 1; }; });
      expected = true;
    };
    testRejectsRulesAndPath = {
      expr = rejects "not both" (remote // { featureFlags = { rules.flags = { }; rulesPath = "/x.json"; }; });
      expected = true;
    };
    testRejectsLiteralDriveSecret = {
      expr = rejects "typed options manage" (remote // { extraEnv = [{ name = "GOOGLE_DRIVE_CLIENT_SECRET"; value = "x"; }]; });
      expected = true;
    };
    testWarnsFakeDrive = {
      expr = map (hasInfix "in-memory Drive fixture") (warningsFor (remote // { googleDrive.mode = "fake"; }));
      expected = [ true ];
    };
    testRejectsNoSurface = {
      expr = rejects "at least one of" (remote // { features.ragPipeline = false; });
      expected = true;
    };
    testRejectsBadEnum = {
      expr = fails (dsLib.evalInstance { settings = lib.recursiveUpdate remote { conversion.engine = "cloud"; }; }).conversion.engine;
      expected = true;
    };

    # --- warnings -----------------------------------------------------------
    testWarnsUnauthenticatedPublicMcp = {
      expr = map (hasInfix "/mcp is unauthenticated") (warningsFor (remote // { mcp.allowedHosts = [ "studio.example.com" "localhost:*" ]; }));
      expected = [ true ];
    };
    testWarnsWildcardMcp = {
      expr = builtins.length (warningsFor (remote // { mcp.allowedHosts = [ "*" ]; }));
      expected = 1;
    };
    testNoWarningLoopbackOnly = { expr = warningsFor remote; expected = [ ]; };
  };

  failures = lib.runTests cases;
in
{
  check =
    if failures != [ ]
    then throw "docling-studio nix tests failed:\n${lib.generators.toPretty { } failures}"
    else
      pkgs.runCommand "docling-studio-nix-tests"
        {
          manifests = builtins.toJSON (map objects [ minimal oidc limits ]);
          passAsFile = [ "manifests" ];
        } ''
        mkdir $out
        cp $manifestsPath $out/manifests.json
        echo "${toString (builtins.length (builtins.attrNames cases))} nix tests passed" > $out/result
      '';

  # main (oidc) in docling-studio, big (limits) in docling-big.
  serveYAML = (render serve).kubernetes.resultYAML;

  examplesYAML = (render (oidc // {
    instances = oidc.instances // { big = limits.instances.big // { namespace = "docling-big"; }; };
  })).kubernetes.resultYAML;
}
