resource "zitadel_application_oidc" "app" {
  org_id           = var.org_id
  project_id       = var.project_id
  name             = var.app_name
  redirect_uris    = var.redirect_uris
  response_types   = ["OIDC_RESPONSE_TYPE_CODE"]
  grant_types      = ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE"]
  auth_method_type = "OIDC_AUTH_METHOD_TYPE_POST"

  access_token_type            = "OIDC_TOKEN_TYPE_BEARER"
  access_token_role_assertion  = true
  id_token_role_assertion      = true
  id_token_userinfo_assertion  = true
  skip_native_app_success_page = false
  dev_mode                     = false
}

resource "random_password" "cookie_secret" {
  length  = 32
  numeric = true
  special = true
  upper   = true
  lower   = true
}

resource "kubernetes_secret" "oidc_credentials" {
  metadata {
    name      = var.secret_name
    namespace = var.namespace
  }

  data = {
    client_id     = zitadel_application_oidc.app.client_id
    client_secret = zitadel_application_oidc.app.client_secret
    issuer        = var.issuer_url
    cookie_secret = base64encode(random_password.cookie_secret.result)
    # Consumed by the app as MCP_OIDC_AUDIENCE: Zitadel puts the project
    # ID in the `aud` of access tokens issued to every app of the project.
    project_id = var.project_id
  }
}

# --- MCP OAuth clients -------------------------------------------------------
# The Docling Studio app (MCP_AUTH_MODE=oidc) validates Zitadel JWT access
# tokens on /mcp. Zitadel has no Dynamic Client Registration, so MCP clients
# use these pre-registered apps. Both issue JWT access tokens with roles
# asserted so the resource server can check MCP_REQUIRED_ROLE offline.

# claude.ai (also used by Claude Desktop/mobile, whose connectors are run from
# Anthropic's cloud): web app, authorization code + PKCE, no client secret
# (auth method NONE). Zitadel's compliance rules put no auth-method
# constraint on WEB apps, and the token endpoint then requires the PKCE
# verifier. Without a secret it no longer matters whether claude.ai would
# send it as client_secret_basic or client_secret_post. claude.ai's "Use your
# own OAuth client" form takes a client ID with an optional secret.
resource "zitadel_application_oidc" "mcp_claude_ai" {
  org_id           = var.org_id
  project_id       = var.project_id
  name             = "${var.app_name}-mcp-claude-ai"
  app_type         = "OIDC_APP_TYPE_WEB"
  redirect_uris    = var.mcp_web_redirect_uris
  response_types   = ["OIDC_RESPONSE_TYPE_CODE"]
  grant_types      = ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE", "OIDC_GRANT_TYPE_REFRESH_TOKEN"]
  auth_method_type = "OIDC_AUTH_METHOD_TYPE_NONE"

  access_token_type            = "OIDC_TOKEN_TYPE_JWT"
  access_token_role_assertion  = true
  id_token_role_assertion      = true
  id_token_userinfo_assertion  = true
  skip_native_app_success_page = false
  dev_mode                     = false
}

# Claude Code CLI: public native client, PKCE, no secret. dev_mode is not
# needed: for NATIVE apps, zitadel/oidc (v3.45.0, used by Zitadel v4.10.1)
# validateAuthReqRedirectURINative accepts registered http loopback/localhost
# redirects without DevMode and matches them ignoring the port (RFC 8252
# section 7.3). DevMode only matters for http redirects on WEB/USER_AGENT apps.
resource "zitadel_application_oidc" "mcp_native" {
  org_id           = var.org_id
  project_id       = var.project_id
  name             = "${var.app_name}-mcp-native"
  app_type         = "OIDC_APP_TYPE_NATIVE"
  redirect_uris    = var.mcp_native_redirect_uris
  response_types   = ["OIDC_RESPONSE_TYPE_CODE"]
  grant_types      = ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE", "OIDC_GRANT_TYPE_REFRESH_TOKEN"]
  auth_method_type = "OIDC_AUTH_METHOD_TYPE_NONE"

  access_token_type            = "OIDC_TOKEN_TYPE_JWT"
  access_token_role_assertion  = true
  id_token_role_assertion      = true
  id_token_userinfo_assertion  = true
  skip_native_app_success_page = true
  dev_mode                     = false
}

# Not mounted by any pod: a place for an operator to read the connector
# credentials (kubectl get secret <mcp_secret_name> -n <namespace> -o json).
resource "kubernetes_secret" "mcp_clients" {
  metadata {
    name      = var.mcp_secret_name
    namespace = var.namespace
  }

  data = {
    claude_ai_client_id = zitadel_application_oidc.mcp_claude_ai.client_id
    native_client_id    = zitadel_application_oidc.mcp_native.client_id
    issuer              = var.issuer_url
    project_id          = var.project_id
  }
}
