# Example `docling-studio` configs, used by the tests and the docs.
# Hosts and secrets are placeholders.
{
  # The least a remote-engine instance needs.
  minimal = {
    enable = true;
    instances.main = {
      conversion.doclingServeUrl = "http://docling-serve.docling-serve.svc.cluster.local:5001";
    };
  };

  # Web API behind OIDC, /mcp as an OAuth protected resource.
  oidc = {
    enable = true;
    instances.main = {
      image = "ghcr.io/scub-france/docling-studio:latest-remote";
      conversion = {
        doclingServeUrl = "http://docling-serve.docling-serve.svc.cluster.local:5001";
        apiKeySecretRef = { name = "docling-studio"; key = "docling-serve-api-key"; };
      };
      auth = {
        mode = "oidc";
        issuer = "https://auth.example.com";
        claimPreset = "zitadel";
      };
      apiAllowedHosts = [ "studio.example.com" ];
      storeSecretKeySecretRef = { name = "docling-studio"; key = "store-secret-key"; };
      googleDrive = {
        mode = "google";
        enable = true;
        clientId = "1234567890-example.apps.googleusercontent.com";
        clientSecretSecretRef = { name = "docling-studio"; key = "google-drive-client-secret"; };
      };
      features.graphView = false;
      featureFlags.rules.flags."integrations.google_drive" = {
        default = false;
        rules = [{ when.role = "admin"; value = true; }];
      };
      mcp = {
        allowedHosts = [ "studio.example.com" "127.0.0.1:*" "localhost:*" "[::1]:*" ];
        studioBaseUrl = "https://studio.example.com";
        auth = {
          mode = "oidc";
          resourceUrl = "https://studio.example.com/mcp";
          audienceSecretRef = { name = "docling-studio"; key = "mcp-audience"; };
          requiredRole = "mcp";
        };
      };
    };
  };

  # Local engine with raised limits.
  limits = {
    enable = true;
    namespace = "docling-big";
    instances.big = {
      conversion.engine = "local";
      storage = { size = "50Gi"; storageClass = "fast-ssd"; };
      limits = {
        maxUploadMb = 200;
        requestBodyHeadroomMb = 20;
        maxPageCount = 500;
        rateLimitRpm = 0;
        conversionTimeoutSeconds = 1800;
        lockTimeoutSeconds = 600;
        documentTimeoutSeconds = 300;
        maxConcurrentAnalyses = 1;
        batchPageSize = 10;
        mcp = { maxReadTokens = 8000; maxRounds = 8; };
        resources = {
          requests = { cpu = "1"; memory = "4Gi"; };
          limits = { cpu = "4"; memory = "8Gi"; };
        };
      };
    };
  };

  # Docling Serve run by the module, shared by two remote instances; a third
  # instance converts locally and does not use it.
  serve = {
    enable = true;
    doclingServe = {
      enable = true;
      apiKeySecretRef = { name = "docling-serve"; key = "api-key"; };
      numWorkers = 2;
      nodeSelector."kubernetes.io/arch" = "amd64";
    };
    instances = {
      main.limits = {
        maxUploadMb = 100;
        maxPageCount = 400;
        conversionTimeoutSeconds = 1800;
        lockTimeoutSeconds = 600;
      };
      staging.limits.maxPageCount = 200;
      lab.conversion.engine = "local";
    };
  };
}
