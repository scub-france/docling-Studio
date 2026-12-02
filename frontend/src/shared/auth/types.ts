export type AuthMode = 'disabled' | 'fake-oidc' | 'oidc'

export interface PrincipalView {
  userId: string
  orgId: string
  roles: string[]
  email?: string | null
  displayName?: string | null
  issuer?: string | null
}

export interface DevPersona {
  id: string
  email: string
  displayName: string
  orgId: string
  orgName: string
  roles: string[]
}

export interface AuthConfigResponse {
  mode: AuthMode
  issuerUrl?: string | null
  clientId?: string | null
  scopes?: string[]
  personas?: DevPersona[]
}

export const OPENFEATURE_FLAG_KEYS = {
  studioMode: 'studio.mode',
  ragPipeline: 'rag.pipeline',
  inspectMode: 'rag.inspect',
  linkedMode: 'rag.linked',
  analysisEditor: 'analysis.editor',
  ask: 'ask.surface',
  reasoning: 'ask.reasoning',
  mcpServer: 'mcp.server',
  mcpApps: 'mcp.apps',
  mcpCitationCard: 'mcp.citation_card',
} as const

export type OpenFeatureFlagKey = (typeof OPENFEATURE_FLAG_KEYS)[keyof typeof OPENFEATURE_FLAG_KEYS]
