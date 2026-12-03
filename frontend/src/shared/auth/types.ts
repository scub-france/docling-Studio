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
  chunking: 'chunking.enabled',
  ingestion: 'ingestion.enabled',
  graphView: 'graph.view',
  analysisJsonImport: 'analyses.json_import',
  pasteImage: 'documents.paste_image',
  adminConfigWrite: 'admin.config_write',
  disclaimer: 'ui.disclaimer_banner',
  googleDrive: 'integrations.google_drive',
  unifiedDocsView: 'ui.unified_docs_view',
} as const

export type OpenFeatureFlagKey = (typeof OPENFEATURE_FLAG_KEYS)[keyof typeof OPENFEATURE_FLAG_KEYS]

export const OPENFEATURE_QUOTA_KEYS = {
  maxFileSizeMb: 'limits.max_file_size_mb',
  maxPageCount: 'limits.max_page_count',
  maxPasteImageMb: 'limits.max_paste_image_mb',
  rateLimitRpm: 'limits.rate_limit_rpm',
  defaultTableMode: 'conversion.default_table_mode',
  batchPageSize: 'conversion.batch_page_size',
  askMaxIterations: 'ask.max_iterations',
} as const

export type OpenFeatureQuotaKey =
  (typeof OPENFEATURE_QUOTA_KEYS)[keyof typeof OPENFEATURE_QUOTA_KEYS]
