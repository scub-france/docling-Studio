# Zitadel recipe for Docling Studio

A Terraform module that registers Docling Studio's OpenID Connect applications
in an existing Zitadel project and publishes their credentials as Kubernetes
Secrets. It pairs with the Nix module (`kubenixModules.default`) and an
authenticating proxy such as oauth2-proxy; the walk-through is in
[Deploy with Zitadel](../../../docs/operations/deploying-with-zitadel.md).

The module does **not** create the Zitadel project, its roles or its users, and
it does not render any workload. You pass in the project and organization IDs.

## What it creates

| Resource | Purpose |
|----------|---------|
| `zitadel_application_oidc.app` | The web app oauth2-proxy logs users in with: authorization code, client secret in the POST body, opaque (bearer) access tokens. |
| `random_password.cookie_secret` | 32-character secret for oauth2-proxy's session cookie. |
| `kubernetes_secret.oidc_credentials` | The proxy's credentials and the project ID (see below). |
| `zitadel_application_oidc.mcp_claude_ai` | Pre-registered MCP client for claude.ai (also Claude Desktop and mobile): web app, authorization code with PKCE, no client secret, refresh token grant, JWT access tokens with roles asserted. |
| `zitadel_application_oidc.mcp_native` | Pre-registered MCP client for Claude Code: native app, PKCE, no client secret, refresh token grant, JWT access tokens with roles asserted. |
| `kubernetes_secret.mcp_clients` | The two MCP client IDs, for an operator to read. No pod mounts it. |

Zitadel has no Dynamic Client Registration, so an MCP client cannot register
itself. The two MCP applications above are registered ahead of time and their
client IDs are entered by hand in the client (claude.ai: *Use your own OAuth
client*; Claude Code: `--client-id`). Both issue **JWT** access tokens, because
Studio only verifies JWTs (an opaque token is refused with `401`). See
[MCP authentication](../../../docs/mcp-server.md#authentication) and its
Zitadel section.

## Inputs

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `project_id` | `string` | required | ID of the Zitadel project. Also the access-token audience. |
| `org_id` | `string` | required | Zitadel organization ID. |
| `issuer_url` | `string` | required | Zitadel issuer URL, e.g. `https://auth.example.com`. |
| `redirect_uris` | `list(string)` | required | Redirect URIs of the oauth2-proxy app, e.g. `["https://studio.example.com/oauth2/callback"]`. |
| `app_name` | `string` | `docling-studio` | Name of the oauth2-proxy app. The MCP apps are named `<app_name>-mcp-claude-ai` and `<app_name>-mcp-native`. |
| `namespace` | `string` | `docling` | Namespace of both Secrets. It must already exist. |
| `secret_name` | `string` | `docling-studio-oidc` | Name of the proxy credentials Secret. |
| `mcp_secret_name` | `string` | `docling-studio-mcp-clients` | Name of the MCP clients Secret. |
| `mcp_web_redirect_uris` | `list(string)` | `["https://claude.ai/api/mcp/auth_callback"]` | Redirect URIs of the claude.ai client. |
| `mcp_native_redirect_uris` | `list(string)` | `["http://localhost:33418/callback"]` | Loopback redirect URIs of the Claude Code client. Zitadel ignores the port on loopback redirects for native apps (RFC 8252 §7.3); pass the same port to `claude mcp add --callback-port`. |

## Outputs

None. The module's results are the two Kubernetes Secrets below.

## Secret `secret_name` (default `docling-studio-oidc`)

| Key | Value | Consumed by |
|-----|-------|-------------|
| `client_id` | Client ID of the oauth2-proxy app | oauth2-proxy `OAUTH2_PROXY_CLIENT_ID` |
| `client_secret` | Its client secret | oauth2-proxy `OAUTH2_PROXY_CLIENT_SECRET` |
| `issuer` | `issuer_url` | oauth2-proxy `OAUTH2_PROXY_OIDC_ISSUER_URL` |
| `cookie_secret` | `base64encode` of the random 32-character password | oauth2-proxy `OAUTH2_PROXY_COOKIE_SECRET` |
| `project_id` | `project_id` | Studio `MCP_OIDC_AUDIENCE`, through the Nix option `mcp.auth.audienceSecretRef = { name = "docling-studio-oidc"; key = "project_id"; }` |

oauth2-proxy is not part of this repository and the module renders no
oauth2-proxy workload: the `OAUTH2_PROXY_*` names are oauth2-proxy's own
environment variables, and wiring them to these keys is your job.
`MCP_OIDC_AUDIENCE` is Studio's variable (see
[MCP authentication](../../../docs/mcp-server.md#authentication)): Zitadel puts
the project ID in the `aud` of access tokens issued to any application of the
project, so one value validates tokens from all three apps.

## Secret `mcp_secret_name` (default `docling-studio-mcp-clients`)

| Key | Value | Use |
|-----|-------|-----|
| `claude_ai_client_id` | Client ID of the claude.ai app | Entered in claude.ai (leave the client secret empty) |
| `native_client_id` | Client ID of the Claude Code app | `claude mcp add --client-id` |
| `issuer` | `issuer_url` | Reference |
| `project_id` | `project_id` | Reference |

## Usage

```hcl
module "docling_studio_zitadel" {
  source = "github.com/scub-france/Docling-Studio//deploy/terraform/zitadel?ref=<release-tag>"

  project_id    = zitadel_project.docling_studio.id
  org_id        = data.zitadel_org.default.id
  issuer_url    = "https://auth.example.com"
  redirect_uris = ["https://studio.example.com/oauth2/callback"]
  namespace     = "docling-studio"
}
```

The caller configures the `zitadel` and `kubernetes` providers; the module
only declares the required provider versions (`zitadel/zitadel ~> 2.0`,
`hashicorp/kubernetes ~> 2.0`, `hashicorp/random ~> 3.5`).
