variable "project_id" {
  description = "The ID of the Zitadel project"
  type        = string
}

variable "org_id" {
  description = "Zitadel organization ID"
  type        = string
}

variable "app_name" {
  description = "Friendly name for the OIDC application"
  type        = string
  default     = "docling-studio"
}

variable "redirect_uris" {
  description = "Allowed redirect URIs for oauth2-proxy, e.g. https://studio.example.com/oauth2/callback"
  type        = list(string)
}

variable "namespace" {
  description = "Namespace where the generated secret should live"
  type        = string
  default     = "docling"
}

variable "secret_name" {
  description = "Name of the Kubernetes secret to populate"
  type        = string
  default     = "docling-studio-oidc"
}

variable "issuer_url" {
  description = "Zitadel issuer URL"
  type        = string
}

variable "mcp_web_redirect_uris" {
  description = "Redirect URIs for the claude.ai MCP connector web client"
  type        = list(string)
  default     = ["https://claude.ai/api/mcp/auth_callback"]
}

variable "mcp_native_redirect_uris" {
  description = "Loopback redirect URIs for native MCP clients (Claude Code --callback-port)"
  type        = list(string)
  default     = ["http://localhost:33418/callback"]
}

variable "mcp_secret_name" {
  description = "Kubernetes secret holding the MCP client credentials (not mounted by any pod)"
  type        = string
  default     = "docling-studio-mcp-clients"
}
