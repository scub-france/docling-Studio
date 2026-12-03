import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import {
  OPENFEATURE_FLAG_KEYS,
  OPENFEATURE_QUOTA_KEYS,
  registerAccessTokenProvider,
  resolveAccessToken,
} from './index'

describe('tokenProvider', () => {
  beforeEach(() => {
    registerAccessTokenProvider(null)
  })

  afterEach(() => {
    registerAccessTokenProvider(null)
  })

  it('returns null when no token provider is registered', async () => {
    await expect(resolveAccessToken()).resolves.toBeNull()
  })

  it('resolves a token from a synchronous getter', async () => {
    registerAccessTokenProvider(() => 'sync-jwt-token')
    await expect(resolveAccessToken()).resolves.toBe('sync-jwt-token')
  })

  it('resolves a token from an asynchronous getter', async () => {
    registerAccessTokenProvider(async () => 'async-jwt-token')
    await expect(resolveAccessToken()).resolves.toBe('async-jwt-token')
  })

  it('returns null when the getter returns null or empty string', async () => {
    registerAccessTokenProvider(() => null)
    await expect(resolveAccessToken()).resolves.toBeNull()

    registerAccessTokenProvider(() => '')
    await expect(resolveAccessToken()).resolves.toBeNull()

    registerAccessTokenProvider(async () => '   ')
    await expect(resolveAccessToken()).resolves.toBeNull()
  })

  it('replaces a previously registered provider and resets on null', async () => {
    registerAccessTokenProvider(() => 'first-token')
    await expect(resolveAccessToken()).resolves.toBe('first-token')

    registerAccessTokenProvider(async () => 'second-token')
    await expect(resolveAccessToken()).resolves.toBe('second-token')

    registerAccessTokenProvider(null)
    await expect(resolveAccessToken()).resolves.toBeNull()
  })

  it('re-exports canonical OpenFeature flag and quota keys from the shared auth barrel', () => {
    expect(OPENFEATURE_FLAG_KEYS).toEqual({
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
    })

    expect(OPENFEATURE_QUOTA_KEYS).toEqual({
      maxFileSizeMb: 'limits.max_file_size_mb',
      maxPageCount: 'limits.max_page_count',
      maxPasteImageMb: 'limits.max_paste_image_mb',
      rateLimitRpm: 'limits.rate_limit_rpm',
      defaultTableMode: 'conversion.default_table_mode',
      batchPageSize: 'conversion.batch_page_size',
      askMaxIterations: 'ask.max_iterations',
    })
  })
})
