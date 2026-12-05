# Deploying with Zitadel

This page is a recipe for putting Docling Studio on a public host with
[Zitadel](https://zitadel.com) as the identity provider. It builds on
[Deploy with Nix and kubenix](deploying-with-nix.md); the Terraform that
registers the Zitadel applications is in
[`deploy/terraform/zitadel`](https://github.com/scub-france/Docling-Studio/tree/main/deploy/terraform/zitadel).

Two things are protected, in two different ways:

| Surface | Protected by | Why |
|---------|--------------|-----|
| The web UI and `/api` | An authenticating proxy (oauth2-proxy) at the edge | Studio's own `AUTH_MODE=oidc` does not cover everything, see below. |
| `/mcp` | Studio itself, with Zitadel JWT access tokens (`MCP_AUTH_MODE=oidc`) | MCP clients do an OAuth flow against Zitadel, not a browser login through the proxy. |

## The web UI: oauth2-proxy at the edge

Put an authenticating proxy in front of the Service and leave `AUTH_MODE`
unset (`disabled`). `AUTH_MODE=oidc` is the other way to gate the UI: the app
requires a Bearer JWT on every `/api/*` route and its web app signs users in
itself (see [API authentication](../configuration.md#api-authentication)).
Behind a proxy that already authenticates every request it is redundant, and
it would add a second login with a client of the app's own. It also does not
gate `/mcp`, which has its own switch, `MCP_AUTH_MODE`. Choose one gate for
the UI, and never publish an instance with neither: with `AUTH_MODE=disabled`
every `/api/*` route runs without a token as the built-in system principal.

Operationally:

- Register an application for the proxy in Zitadel (the Terraform module does:
  authorization code, client secret in the POST body, opaque access tokens).
  oauth2-proxy authenticates with the ID token, so the access-token type does
  not matter to it.
- To restrict who may sign in, require a role at login on the Zitadel project
  (for example `user`) and grant it only to the intended users. The proxy can
  also restrict sign-in to a list of email addresses.
- Give the proxy's upstream timeout at least `outputs.proxyTimeoutSeconds`, and
  every layer in front of the pod a body limit of at least
  `outputs.requestBodyLimitBytes`. See
  [Request size, from the edge to the backend](deploying-with-nix.md#request-size-from-the-edge-to-the-backend).
  oauth2-proxy has no body limit of its own; the ingress or its buffering
  middleware enforces one.

## `/mcp`: OAuth with Zitadel JWT access tokens

With `MCP_AUTH_MODE=oidc`, `/mcp` is an OAuth 2.1 protected resource with
Zitadel as its authorization server. Studio serves the discovery metadata and
validates the tokens; it never issues them. The full behaviour, error codes
and variables are in [MCP authentication](../mcp-server.md#authentication).
The Nix options that render them:

| Variable | Nix option | Value |
|----------|------------|-------|
| `MCP_AUTH_MODE` | `mcp.auth.mode` | `oidc` |
| `MCP_RESOURCE_URL` | `mcp.auth.resourceUrl` | The public URL clients connect to, e.g. `https://studio.example.com/mcp` |
| `MCP_OIDC_ISSUER_URL` | `mcp.auth.issuer` (defaults to `auth.issuer`) | Your Zitadel issuer |
| `MCP_OIDC_AUDIENCE` | `mcp.auth.audience` or `mcp.auth.audienceSecretRef` | The Zitadel **project ID**. The Terraform module stores it under the key `project_id` of its Secret, so reference it with `audienceSecretRef`. |
| `MCP_REQUIRED_ROLE` | `mcp.auth.requiredRole` | A project role the token must carry. Without it, any valid token is accepted. |
| `OIDC_CLAIM_PRESET` | `auth.claimPreset` | `zitadel`. The module renders it for MCP OAuth even though `AUTH_MODE` stays disabled. |
| `MCP_ALLOWED_HOSTS` | `mcp.allowedHosts` | Must contain the host of `resourceUrl` exactly (evaluation fails otherwise) |

```nix
docling-studio.instances.main = {
  mcp.allowedHosts = [ "studio.example.com" ];
  mcp.studioBaseUrl = "https://studio.example.com";
  auth.claimPreset = "zitadel";
  mcp.auth = {
    mode = "oidc";
    resourceUrl = "https://studio.example.com/mcp";
    issuer = "https://auth.example.com";
    audienceSecretRef = { name = "docling-studio-oidc"; key = "project_id"; };
    requiredRole = "mcp-reader";
  };
};
```

!!! note "`MCP_AUTH_MODE` is process-wide"
    It applies to every way of reaching the pod, including an in-cluster or
    private-network ingress that bypasses the proxy: `/mcp` there needs a token
    too. The advertised resource is the public URL, so OAuth clients should use
    the public URL.

### Paths that bypass the proxy

Studio authenticates these itself, so the proxy must not sit in front of them.
The instance exports them as `outputs.selfAuthenticatedPaths`, non-empty only
with `mcp.auth.mode = "oidc"`:

- `/mcp`
- `/.well-known/oauth-protected-resource`: RFC 9728 metadata.
- `/.well-known/oauth-authorization-server`: a mirror of Zitadel's
  `openid-configuration`, for clients that only try RFC 8414 discovery on the
  MCP host.

Route each path exactly and as a prefix of `<path>/`, straight to the Service,
and derive the list from the output instead of repeating it. Doing it in the
ingress rather than as proxy skip-auth routes also keeps long MCP streams out
of the proxy and out of any buffering middleware, which would hold whole
responses (`outputs.streamingPaths` names them). If a CDN or WAF in front has
geographic or bot rules, it must let the MCP client's servers reach `/mcp` and
`/.well-known/` on your host, and `/.well-known/`, `/oauth/v2/token` and
`/oauth/v2/keys` on the Zitadel host. claude.ai only connects on port 443.

## Zitadel setup

Zitadel has no Dynamic Client Registration, so MCP clients use applications
registered ahead of time. The Terraform module registers them; the manual
steps are in [MCP authentication, Zitadel](../mcp-server.md#zitadel).

1. **Project and roles.** Create the project and note its ID. Turn on
   **Assert Roles on Authentication** so roles reach the tokens. Create the
   role for `MCP_REQUIRED_ROLE` (and the login role of the web UI, if you use
   one) and grant them to the users who may connect. The Terraform module
   does not manage the project, its roles or its grants.
2. **Applications**, with `deploy/terraform/zitadel`:
   - the oauth2-proxy web app;
   - `<app_name>-mcp-claude-ai`: web app, authorization code with PKCE, no
     client secret, authorization code and refresh token grants (claude.ai
     adds `offline_access`), redirect `https://claude.ai/api/mcp/auth_callback`;
   - `<app_name>-mcp-native`: native app, PKCE, no client secret, same grants,
     loopback redirect `http://localhost:33418/callback`. `dev_mode` stays
     off: Zitadel accepts `http` loopback redirects for native apps and
     ignores the port.
   - both MCP apps issue JWT access tokens with roles asserted. Studio refuses
     opaque tokens.
3. **Secrets.** The module writes two Kubernetes Secrets: the proxy's
   credentials and the project ID, and the MCP client IDs. Its
   [README](https://github.com/scub-france/Docling-Studio/blob/main/deploy/terraform/zitadel/README.md)
   lists each key and what consumes it.

### Order

1. Apply the Terraform module. It must run **before** the Studio deployment is
   applied, because the Deployment's `MCP_OIDC_AUDIENCE` reads the
   `project_id` key of the Secret it creates, and the namespace must exist for
   the Secrets.
2. Deploy the image, the Nix-rendered manifests and the proxy.
3. Add any WAF or CDN rule for the MCP client's servers.

## Connect the clients

Read the client IDs from the MCP clients Secret:

```bash
kubectl -n <namespace> get secret docling-studio-mcp-clients \
  -o go-template='{{range $k, $v := .data}}{{$k}}={{$v | base64decode}}{{"\n"}}{{end}}'
```

- **claude.ai** (also Claude Desktop and mobile, whose connectors run from
  Anthropic's cloud): Settings → Connectors → Add custom connector, with the
  URL `https://studio.example.com/mcp`. Under the OAuth client option choose
  "Use your own OAuth client", enter `claude_ai_client_id` and leave the secret
  empty. Anthropic's published identity and automatic registration do not
  work, because Zitadel supports neither client-metadata documents nor dynamic
  registration. Sign in to Zitadel as a user holding the required role.
- **Claude Code**:

  ```bash
  claude mcp add --transport http --client-id <native_client_id> --callback-port 33418 \
    docling-studio https://studio.example.com/mcp
  ```

  Then run `/mcp` to complete the browser login. Zitadel ignores the loopback
  port, but keep `--callback-port` equal to the port in the registered redirect
  URI (`mcp_native_redirect_uris`).
