import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { OpenFeature } from '@openfeature/web-sdk'
import {
  OPENFEATURE_FLAG_KEYS,
  OPENFEATURE_QUOTA_KEYS,
  registerAccessTokenProvider,
} from '@/shared/auth'
import {
  appDefaultTableMode,
  appMaxFileSizeMb,
  appMaxPageCount,
  appMaxPasteImageMb,
} from '../../shared/appConfig'
import { resetOpenFeatureClient } from './openfeatureClient'
import { useFeatureFlagStore } from './store'

const mockApiFetch = vi.fn()
vi.mock('../../shared/api/http', () => ({
  apiFetch: (...args: unknown[]) => mockApiFetch(...args),
}))

function ofrepJsonResponse(flags: unknown[], status = 200): Response {
  return new Response(JSON.stringify({ flags }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('useFeatureFlagStore', () => {
  beforeEach(async () => {
    vi.restoreAllMocks()
    registerAccessTokenProvider(null)
    await resetOpenFeatureClient()
    setActivePinia(createPinia())
    appMaxFileSizeMb.value = 0
    appMaxPageCount.value = 0
    appMaxPasteImageMb.value = 10
    appDefaultTableMode.value = 'accurate'
    mockApiFetch.mockReset()
  })

  afterEach(async () => {
    registerAccessTokenProvider(null)
    await resetOpenFeatureClient()
    vi.restoreAllMocks()
  })

  it('starts unloaded with flags disabled', () => {
    const store = useFeatureFlagStore()
    expect(store.loaded).toBe(false)
    expect(store.isEnabled('chunking')).toBe(false)
    expect(store.isEnabled('disclaimer')).toBe(false)
  })

  it('enables chunking when engine is local', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.engine).toBe('local')
    expect(store.loaded).toBe(true)
    expect(store.isEnabled('chunking')).toBe(true)
  })

  it('enables chunking when engine is remote', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'remote' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.engine).toBe('remote')
    expect(store.isEnabled('chunking')).toBe(true)
  })

  it('enables disclaimer when deploymentMode is huggingface', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      deploymentMode: 'huggingface',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.deploymentMode).toBe('huggingface')
    expect(store.isEnabled('disclaimer')).toBe(true)
  })

  it('disables disclaimer when deploymentMode is self-hosted', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      deploymentMode: 'self-hosted',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('disclaimer')).toBe(false)
  })

  it('defaults deploymentMode to self-hosted when missing', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.deploymentMode).toBe('self-hosted')
    expect(store.isEnabled('disclaimer')).toBe(false)
  })

  it('reads maxFileSizeMb from health response', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', maxFileSizeMb: 100 })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.maxFileSizeMb).toBe(100)
  })

  it('defaults maxFileSizeMb to 0 when missing', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.maxFileSizeMb).toBe(0)
  })

  it('enables ingestion when ingestionAvailable is true', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ingestionAvailable: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.ingestionAvailable).toBe(true)
    expect(store.isEnabled('ingestion')).toBe(true)
  })

  it('disables ingestion when ingestionAvailable is false', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ingestionAvailable: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.ingestionAvailable).toBe(false)
    expect(store.isEnabled('ingestion')).toBe(false)
  })

  it('defaults ingestionAvailable to false when missing', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.ingestionAvailable).toBe(false)
    expect(store.isEnabled('ingestion')).toBe(false)
  })

  it('enables reasoning when reasoningAvailable is true', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      reasoningAvailable: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.reasoningAvailable).toBe(true)
    expect(store.isEnabled('reasoning')).toBe(true)
  })

  it('disables reasoning when reasoningAvailable is false', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      reasoningAvailable: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.reasoningAvailable).toBe(false)
    expect(store.isEnabled('reasoning')).toBe(false)
  })

  it('defaults reasoningAvailable to false when missing', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.reasoningAvailable).toBe(false)
    expect(store.isEnabled('reasoning')).toBe(false)
  })

  it('hides Ask when askMode is hidden, even with the runner wired', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      reasoningAvailable: true,
      askMode: 'hidden',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.askVisible).toBe(false)
    expect(store.isEnabled('ask')).toBe(false)
    expect(store.isEnabled('reasoning')).toBe(false)
  })

  it('shows Ask when askMode is visible', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      reasoningAvailable: true,
      askMode: 'visible',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('ask')).toBe(true)
    expect(store.isEnabled('reasoning')).toBe(true)
  })

  it('keeps Settings › Reasoning reachable when visible but the runner is off', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      reasoningAvailable: false,
      askMode: 'visible',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('ask')).toBe(true)
    expect(store.isEnabled('reasoning')).toBe(false)
  })

  it('reads a missing askMode as visible, as an older backend behaved', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', reasoningAvailable: true })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.askVisible).toBe(true)
    expect(store.isEnabled('ask')).toBe(true)
  })

  it('keeps Ask hidden until health has loaded', () => {
    const store = useFeatureFlagStore()
    expect(store.isEnabled('ask')).toBe(false)
  })

  it('reload re-fetches health and updates reasoningAvailable (#317)', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', reasoningAvailable: false })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('reasoning')).toBe(false)

    // A runtime-config write flipped the backend flag — reload must not be
    // memoized away like load() is.
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', reasoningAvailable: true })
    await store.reload()

    expect(mockApiFetch).toHaveBeenCalledTimes(2)
    expect(store.reasoningAvailable).toBe(true)
    expect(store.isEnabled('reasoning')).toBe(true)
  })

  it('handles health endpoint failure gracefully', async () => {
    mockApiFetch.mockRejectedValue(new Error('Network error'))
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.loaded).toBe(true)
    expect(store.error).toBe('Network error')
    expect(store.isEnabled('chunking')).toBe(false)
    expect(store.isEnabled('disclaimer')).toBe(false)
    expect(store.isEnabled('analysisEditor')).toBe(false)
  })

  // 0.6.1 — Surface master flags (#257).
  it('exposes studioMode / ragPipeline master flags from /api/health', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      studioModeEnabled: true,
      ragPipelineEnabled: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('studioMode')).toBe(true)
    expect(store.isEnabled('ragPipeline')).toBe(false)
  })

  it('defaults studio off, rag pipeline on when /api/health omits the fields', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('studioMode')).toBe(false)
    expect(store.isEnabled('ragPipeline')).toBe(true)
  })

  it('sub-flags require ragPipeline enabled', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ragPipelineEnabled: false,
      inspectModeEnabled: true,
      linkedModeEnabled: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('inspectMode')).toBe(false)
    expect(store.isEnabled('linkedMode')).toBe(false)
  })

  // 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257).
  it('exposes inspectMode / linkedMode flags from /api/health', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ragPipelineEnabled: true,
      inspectModeEnabled: false,
      linkedModeEnabled: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('inspectMode')).toBe(false)
    expect(store.isEnabled('linkedMode')).toBe(true)
  })

  it('exposes the independent analysis editor flag from /api/health', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ragPipelineEnabled: false,
      analysisEditorEnabled: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('analysisEditor')).toBe(false)

    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ragPipelineEnabled: false,
      analysisEditorEnabled: true,
    })
    await store.reload()
    expect(store.isEnabled('analysisEditor')).toBe(true)
  })

  it('uses safe defaults when /api/health omits feature flags', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('inspectMode')).toBe(true)
    expect(store.isEnabled('linkedMode')).toBe(true)
    expect(store.isEnabled('analysisEditor')).toBe(false)
  })

  it('getModeFlags() maps backend flags to current DocMode keys (#264 / #225)', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      inspectModeEnabled: true,
      linkedModeEnabled: false,
      ingestionAvailable: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    // inspect_mode_enabled gates Parse, linked_mode_enabled gates Chunk.
    // Ingest is always navigable (#225) — the view itself surfaces
    // whether push actions are available.
    expect(store.getModeFlags()).toEqual({ parse: true })
  })

  it('getModeFlags() only exposes the Parse workspace mode', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      inspectModeEnabled: true,
      linkedModeEnabled: true,
      ingestionAvailable: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    // The tab opens regardless; the empty-state inside informs the user.
    expect(store.getModeFlags()).toEqual({ parse: true })
  })

  // load() is now called from two places — main.ts (eager warm-up) and
  // the router beforeEach guard. They must share one in-flight HTTP call
  // and a fully-loaded store must short-circuit subsequent load() calls
  // entirely. Without the dedupe each first navigation would race a
  // second /api/health fetch.
  it('dedupes concurrent load() calls — single in-flight /api/health', async () => {
    let resolveHealth: (value: unknown) => void = () => {}
    mockApiFetch.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveHealth = resolve
        }),
    )
    const store = useFeatureFlagStore()
    const p1 = store.load()
    const p2 = store.load()
    expect(mockApiFetch).toHaveBeenCalledTimes(1)
    resolveHealth({ status: 'ok', engine: 'local' })
    await Promise.all([p1, p2])
    expect(store.loaded).toBe(true)
  })

  it('returns immediately without re-fetching once loaded', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(mockApiFetch).toHaveBeenCalledTimes(1)
    await store.load()
    expect(mockApiFetch).toHaveBeenCalledTimes(1)
  })

  describe('OpenFeature + OFREP multi-tenant evaluation', () => {
    it('evaluates flags via /api/ofrep/v1/evaluate/flags with Bearer token and overrides legacy health booleans', async () => {
      registerAccessTokenProvider(async () => 'jwt-alice-acme')
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        version: '0.8.0',
        engine: 'local',
        deploymentMode: 'self-hosted',
        maxPageCount: 250,
        maxFileSizeMb: 50,
        ingestionAvailable: true,
        reasoningAvailable: true,
        studioModeEnabled: false,
        ragPipelineEnabled: true,
        analysisEditorEnabled: false,
        askMode: 'hidden',
      })

      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
        ofrepJsonResponse([
          { key: OPENFEATURE_FLAG_KEYS.studioMode, value: true, reason: 'TARGETING_MATCH' },
          { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: true, reason: 'STATIC' },
          { key: OPENFEATURE_FLAG_KEYS.inspectMode, value: true, reason: 'STATIC' },
          { key: OPENFEATURE_FLAG_KEYS.linkedMode, value: false, reason: 'TARGETING_MATCH' },
          { key: OPENFEATURE_FLAG_KEYS.analysisEditor, value: true, reason: 'TARGETING_MATCH' },
          { key: OPENFEATURE_FLAG_KEYS.ask, value: true, reason: 'TARGETING_MATCH' },
          { key: OPENFEATURE_FLAG_KEYS.reasoning, value: true, reason: 'STATIC' },
        ]),
      )

      const store = useFeatureFlagStore()
      await store.load()

      expect(fetchSpy).toHaveBeenCalledTimes(1)
      const [url, init] = fetchSpy.mock.calls[0]
      expect(url).toBe('/api/ofrep/v1/evaluate/flags')
      expect(init?.method).toBe('POST')
      expect((init?.headers as Record<string, string>)['Authorization']).toBe(
        'Bearer jwt-alice-acme',
      )

      // Pod capabilities & limits still come from /api/health
      expect(store.engine).toBe('local')
      expect(store.maxPageCount).toBe(250)
      expect(store.maxFileSizeMb).toBe(50)
      expect(store.appVersion).toBe('0.8.0')
      expect(store.isEnabled('chunking')).toBe(true)
      expect(store.isEnabled('ingestion')).toBe(true)

      // Flag states come from OpenFeature OFREP rather than legacy /api/health booleans
      expect(store.studioModeEnabled).toBe(true)
      expect(store.linkedModeEnabled).toBe(false)
      expect(store.analysisEditorEnabled).toBe(true)
      expect(store.askVisible).toBe(true)
      expect(store.isEnabled('studioMode')).toBe(true)
      expect(store.isEnabled('linkedMode')).toBe(false)
      expect(store.isEnabled('analysisEditor')).toBe(true)
      expect(store.isEnabled('ask')).toBe(true)
      expect(store.isEnabled('reasoning')).toBe(true)
      expect(store.error).toBeNull()
    })

    it('setIdentityContext updates OpenFeature EvaluationContext and flips reactive flag refs', async () => {
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        engine: 'local',
        reasoningAvailable: true,
      })

      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
        const body = JSON.parse(String(init?.body ?? '{}'))
        const orgId = body?.context?.org_id
        if (orgId === 'org-beta') {
          return ofrepJsonResponse([
            { key: OPENFEATURE_FLAG_KEYS.studioMode, value: true, reason: 'TARGETING_MATCH' },
            { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: false, reason: 'TARGETING_MATCH' },
            {
              key: OPENFEATURE_FLAG_KEYS.inspectMode,
              value: false,
              reason: 'PRECONDITION_FAILED',
              metadata: { blockedBy: 'rag.pipeline' },
            },
            {
              key: OPENFEATURE_FLAG_KEYS.linkedMode,
              value: false,
              reason: 'PRECONDITION_FAILED',
              metadata: { blockedBy: 'rag.pipeline' },
            },
            {
              key: OPENFEATURE_FLAG_KEYS.analysisEditor,
              value: false,
              reason: 'PRECONDITION_FAILED',
              metadata: { blockedBy: 'rag.inspect' },
            },
            { key: OPENFEATURE_FLAG_KEYS.ask, value: true, reason: 'TARGETING_MATCH' },
            { key: OPENFEATURE_FLAG_KEYS.reasoning, value: true, reason: 'TARGETING_MATCH' },
          ])
        }

        return ofrepJsonResponse([
          { key: OPENFEATURE_FLAG_KEYS.studioMode, value: false, reason: 'DEFAULT' },
          { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: true, reason: 'DEFAULT' },
          { key: OPENFEATURE_FLAG_KEYS.inspectMode, value: true, reason: 'DEFAULT' },
          { key: OPENFEATURE_FLAG_KEYS.linkedMode, value: true, reason: 'DEFAULT' },
          { key: OPENFEATURE_FLAG_KEYS.analysisEditor, value: true, reason: 'DEFAULT' },
          { key: OPENFEATURE_FLAG_KEYS.ask, value: false, reason: 'DEFAULT' },
          {
            key: OPENFEATURE_FLAG_KEYS.reasoning,
            value: false,
            reason: 'PRECONDITION_FAILED',
            metadata: { blockedBy: 'ask.surface' },
          },
        ])
      })

      const store = useFeatureFlagStore()
      await store.load()

      expect(store.identityContext).toEqual({
        orgId: 'default',
        userId: 'system',
        roles: [],
      })
      expect(store.ragPipelineEnabled).toBe(true)
      expect(store.inspectModeEnabled).toBe(true)
      expect(store.studioModeEnabled).toBe(false)
      expect(store.getModeFlags()).toEqual({ parse: true })

      registerAccessTokenProvider(() => 'jwt-charlie-beta')
      await store.setIdentityContext({
        orgId: 'org-beta',
        userId: 'usr_charlie',
        roles: ['admin'],
      })

      expect(store.identityContext).toEqual({
        orgId: 'org-beta',
        userId: 'usr_charlie',
        roles: ['admin'],
      })
      expect(OpenFeature.getContext()).toEqual({
        targetingKey: 'org:org-beta',
        org_id: 'org-beta',
        user_id: 'usr_charlie',
        roles: ['admin'],
      })

      expect(fetchSpy).toHaveBeenCalledTimes(2)
      const [secondUrl, secondInit] = fetchSpy.mock.calls[1]
      expect(secondUrl).toBe('/api/ofrep/v1/evaluate/flags')
      expect((secondInit?.headers as Record<string, string>)['Authorization']).toBe(
        'Bearer jwt-charlie-beta',
      )

      expect(store.studioModeEnabled).toBe(true)
      expect(store.ragPipelineEnabled).toBe(false)
      expect(store.inspectModeEnabled).toBe(false)
      expect(store.linkedModeEnabled).toBe(false)
      expect(store.analysisEditorEnabled).toBe(false)
      expect(store.askVisible).toBe(true)
      expect(store.isEnabled('studioMode')).toBe(true)
      expect(store.isEnabled('ragPipeline')).toBe(false)
      expect(store.isEnabled('inspectMode')).toBe(false)
      expect(store.isEnabled('reasoning')).toBe(true)
      expect(store.getModeFlags()).toEqual({ parse: false })
    })

    it('surfaces PRECONDITION_FAILED and blockedBy metadata via getResolutionDetails()', async () => {
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        engine: 'local',
        reasoningAvailable: true,
      })

      vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
        ofrepJsonResponse([
          { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: true, reason: 'STATIC' },
          { key: OPENFEATURE_FLAG_KEYS.inspectMode, value: false, reason: 'TARGETING_MATCH' },
          {
            key: OPENFEATURE_FLAG_KEYS.analysisEditor,
            value: false,
            reason: 'PRECONDITION_FAILED',
            variant: 'precondition_blocked',
            metadata: { blockedBy: 'rag.inspect' },
          },
          { key: OPENFEATURE_FLAG_KEYS.ask, value: false, reason: 'DEFAULT' },
          {
            key: OPENFEATURE_FLAG_KEYS.reasoning,
            value: false,
            reason: 'PRECONDITION_FAILED',
            metadata: { blockedBy: 'ask.surface' },
          },
          { key: OPENFEATURE_FLAG_KEYS.mcpServer, value: true, reason: 'STATIC' },
          { key: OPENFEATURE_FLAG_KEYS.mcpApps, value: false, reason: 'TARGETING_MATCH' },
          {
            key: OPENFEATURE_FLAG_KEYS.mcpCitationCard,
            value: false,
            reason: 'PRECONDITION_FAILED',
            metadata: { blockedBy: 'mcp.apps' },
          },
        ]),
      )

      const store = useFeatureFlagStore()
      expect(store.getResolutionDetails('analysisEditor')).toEqual({
        value: false,
        reason: 'DEFAULT',
      })

      await store.load()

      expect(store.getResolutionDetails('ragPipeline')).toEqual({
        value: true,
        reason: 'STATIC',
      })
      expect(store.getResolutionDetails('inspectMode')).toEqual({
        value: false,
        reason: 'TARGETING_MATCH',
      })
      expect(store.getResolutionDetails('analysisEditor')).toEqual({
        value: false,
        reason: 'PRECONDITION_FAILED',
        blockedBy: 'rag.inspect',
      })
      expect(store.getResolutionDetails('reasoning')).toEqual({
        value: false,
        reason: 'PRECONDITION_FAILED',
        blockedBy: 'ask.surface',
      })
      expect(store.getResolutionDetails('mcpCitationCard')).toEqual({
        value: false,
        reason: 'PRECONDITION_FAILED',
        blockedBy: 'mcp.apps',
      })
    })

    it('keeps reasoning gated by reasoningAvailable or server CAPABILITY_UNAVAILABLE', async () => {
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        engine: 'local',
        reasoningAvailable: false,
      })

      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
        ofrepJsonResponse([
          { key: OPENFEATURE_FLAG_KEYS.ask, value: true, reason: 'TARGETING_MATCH' },
          { key: OPENFEATURE_FLAG_KEYS.reasoning, value: true, reason: 'STATIC' },
        ]),
      )

      const store = useFeatureFlagStore()
      await store.load()

      expect(store.isEnabled('ask')).toBe(true)
      expect(store.isEnabled('reasoning')).toBe(false)
      expect(store.getResolutionDetails('reasoning')).toEqual({
        value: false,
        reason: 'CAPABILITY_UNAVAILABLE',
        blockedBy: 'capability:reasoning_runner',
      })

      // Now pod reports reasoningAvailable=true, while server OFREP reports CAPABILITY_UNAVAILABLE
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        engine: 'local',
        reasoningAvailable: true,
      })
      fetchSpy.mockImplementation(async () =>
        ofrepJsonResponse([
          { key: OPENFEATURE_FLAG_KEYS.ask, value: true, reason: 'TARGETING_MATCH' },
          {
            key: OPENFEATURE_FLAG_KEYS.reasoning,
            value: false,
            reason: 'CAPABILITY_UNAVAILABLE',
            metadata: { blockedBy: 'capability:reasoning_runner' },
          },
        ]),
      )

      await store.reload()
      expect(store.isEnabled('reasoning')).toBe(false)
      expect(store.getResolutionDetails('reasoning')).toEqual({
        value: false,
        reason: 'CAPABILITY_UNAVAILABLE',
        blockedBy: 'capability:reasoning_runner',
      })
    })

    it('falls back seamlessly to /api/health when OFREP returns 404 or fails, and recovers on login', async () => {
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        engine: 'local',
        studioModeEnabled: false,
        ragPipelineEnabled: true,
        analysisEditorEnabled: false,
      })

      const fetchSpy = vi
        .spyOn(globalThis, 'fetch')
        .mockResolvedValueOnce(new Response('Not Found', { status: 404 }))
        .mockImplementationOnce(async () =>
          ofrepJsonResponse([
            { key: OPENFEATURE_FLAG_KEYS.studioMode, value: true, reason: 'TARGETING_MATCH' },
            { key: OPENFEATURE_FLAG_KEYS.analysisEditor, value: true, reason: 'TARGETING_MATCH' },
          ]),
        )
        .mockResolvedValueOnce(new Response('Unauthorized', { status: 401 }))

      const store = useFeatureFlagStore()
      await store.load()

      // Fallback to /api/health without fatal store error
      expect(store.loaded).toBe(true)
      expect(store.error).toBeNull()
      expect(store.studioModeEnabled).toBe(false)
      expect(store.analysisEditorEnabled).toBe(false)
      expect(store.getResolutionDetails('studioMode')).toEqual({
        value: false,
        reason: 'FALLBACK',
      })

      // Subsequent login + setIdentityContext initializes OFREP and activates tenant flags
      registerAccessTokenProvider(() => 'jwt-login')
      await store.setIdentityContext({
        orgId: 'org-beta',
        userId: 'usr_charlie',
        roles: ['admin'],
      })
      expect(store.studioModeEnabled).toBe(true)
      expect(store.analysisEditorEnabled).toBe(true)

      // Logout clears token; when OFREP returns 401, store reverts to safe /api/health fallbacks
      registerAccessTokenProvider(null)
      await store.setIdentityContext(null)
      expect(store.identityContext).toEqual({
        orgId: 'default',
        userId: 'system',
        roles: [],
      })
      expect(store.studioModeEnabled).toBe(false)
      expect(store.analysisEditorEnabled).toBe(false)
      expect(fetchSpy).toHaveBeenCalledTimes(3)
    })

    it('drives all 7 new boolean switches via OpenFeature while preserving engine/capability intersections and /api/health fallback', async () => {
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        engine: 'local',
        deploymentMode: 'self-hosted',
        ingestionAvailable: true,
        maxPasteImageSizeMb: 15,
      })

      // First load: OFREP unavailable (404) -> legacy /api/health fallback
      const fetchSpy = vi
        .spyOn(globalThis, 'fetch')
        .mockResolvedValueOnce(new Response('Not Found', { status: 404 }))
        .mockImplementationOnce(async () =>
          ofrepJsonResponse([
            { key: OPENFEATURE_FLAG_KEYS.chunking, value: false, reason: 'TARGETING_MATCH' },
            { key: OPENFEATURE_FLAG_KEYS.ingestion, value: false, reason: 'TARGETING_MATCH' },
            { key: OPENFEATURE_FLAG_KEYS.disclaimer, value: true, reason: 'TARGETING_MATCH' },
            { key: OPENFEATURE_FLAG_KEYS.graphView, value: false, reason: 'TARGETING_MATCH' },
            {
              key: OPENFEATURE_FLAG_KEYS.analysisJsonImport,
              value: false,
              reason: 'TARGETING_MATCH',
            },
            { key: OPENFEATURE_FLAG_KEYS.pasteImage, value: false, reason: 'TARGETING_MATCH' },
            {
              key: OPENFEATURE_FLAG_KEYS.adminConfigWrite,
              value: false,
              reason: 'TARGETING_MATCH',
            },
          ]),
        )
        .mockImplementationOnce(async () =>
          ofrepJsonResponse([
            { key: OPENFEATURE_FLAG_KEYS.chunking, value: true, reason: 'STATIC' },
            { key: OPENFEATURE_FLAG_KEYS.ingestion, value: true, reason: 'TARGETING_MATCH' },
            { key: OPENFEATURE_FLAG_KEYS.disclaimer, value: false, reason: 'STATIC' },
            { key: OPENFEATURE_FLAG_KEYS.graphView, value: true, reason: 'TARGETING_MATCH' },
            {
              key: OPENFEATURE_FLAG_KEYS.analysisJsonImport,
              value: true,
              reason: 'TARGETING_MATCH',
            },
            { key: OPENFEATURE_FLAG_KEYS.pasteImage, value: true, reason: 'TARGETING_MATCH' },
            {
              key: OPENFEATURE_FLAG_KEYS.adminConfigWrite,
              value: true,
              reason: 'TARGETING_MATCH',
            },
          ]),
        )

      const store = useFeatureFlagStore()
      await store.load()

      // Fallback values when OFREP is absent
      expect(store.isEnabled('chunking')).toBe(true)
      expect(store.isEnabled('ingestion')).toBe(true)
      expect(store.isEnabled('disclaimer')).toBe(false)
      expect(store.isEnabled('graphView')).toBe(true)
      expect(store.isEnabled('analysisJsonImport')).toBe(true)
      expect(store.isEnabled('pasteImage')).toBe(true)
      expect(store.isEnabled('adminConfigWrite')).toBe(true)
      expect(store.maxPasteImageMb).toBe(15)
      expect(store.rateLimitRpm).toBe(100)
      expect(store.defaultTableMode).toBe('accurate')
      expect(store.batchPageSize).toBe(0)
      expect(store.askMaxIterations).toBe(5)

      // Restricted tenant: OFREP disables chunking, ingestion, graphView, jsonImport, pasteImage, adminConfigWrite and enables disclaimer
      await store.setIdentityContext({
        orgId: 'org-restricted',
        userId: 'usr_viewer',
        roles: ['viewer'],
      })

      expect(store.isEnabled('chunking')).toBe(false)
      expect(store.isEnabled('ingestion')).toBe(false)
      expect(store.isEnabled('disclaimer')).toBe(true)
      expect(store.isEnabled('graphView')).toBe(false)
      expect(store.isEnabled('analysisJsonImport')).toBe(false)
      expect(store.isEnabled('pasteImage')).toBe(false)
      expect(store.isEnabled('adminConfigWrite')).toBe(false)
      expect(store.getResolutionDetails('adminConfigWrite')).toEqual({
        value: false,
        reason: 'TARGETING_MATCH',
      })

      // Admin tenant: OFREP enables all switches; verify chunking still intersects with engine !== null
      await store.setIdentityContext({
        orgId: 'org-admin',
        userId: 'usr_admin',
        roles: ['admin'],
      })

      expect(store.isEnabled('chunking')).toBe(true)
      expect(store.isEnabled('ingestion')).toBe(true)
      expect(store.isEnabled('disclaimer')).toBe(false)
      expect(store.isEnabled('graphView')).toBe(true)
      expect(store.isEnabled('analysisJsonImport')).toBe(true)
      expect(store.isEnabled('pasteImage')).toBe(true)
      expect(store.isEnabled('adminConfigWrite')).toBe(true)

      store.engine = null
      expect(store.isEnabled('chunking')).toBe(false)
      expect(store.getResolutionDetails('chunking')).toEqual({
        value: false,
        reason: 'CAPABILITY_UNAVAILABLE',
        blockedBy: 'capability:conversion_engine',
      })
      expect(fetchSpy).toHaveBeenCalledTimes(3)
    })

    it('live-updates per-tenant quotas and shared appConfig refs when setIdentityContext switches orgs', async () => {
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        engine: 'local',
        maxFileSizeMb: 50,
        maxPageCount: 0,
        maxPasteImageSizeMb: 10,
      })

      vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
        const body = JSON.parse(String(init?.body ?? '{}'))
        const orgId = body?.context?.org_id
        if (orgId === 'org-enterprise') {
          return ofrepJsonResponse([
            {
              key: OPENFEATURE_QUOTA_KEYS.maxFileSizeMb,
              value: 200,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_QUOTA_KEYS.maxPageCount,
              value: 20,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_QUOTA_KEYS.maxPasteImageMb,
              value: 30,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_QUOTA_KEYS.rateLimitRpm,
              value: 500,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_QUOTA_KEYS.defaultTableMode,
              value: 'fast',
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_QUOTA_KEYS.batchPageSize,
              value: 25,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_QUOTA_KEYS.askMaxIterations,
              value: 10,
              reason: 'TARGETING_MATCH',
            },
          ])
        }

        return ofrepJsonResponse([
          { key: OPENFEATURE_QUOTA_KEYS.maxFileSizeMb, value: 50, reason: 'DEFAULT' },
          { key: OPENFEATURE_QUOTA_KEYS.maxPageCount, value: 0, reason: 'DEFAULT' },
          { key: OPENFEATURE_QUOTA_KEYS.maxPasteImageMb, value: 10, reason: 'DEFAULT' },
          { key: OPENFEATURE_QUOTA_KEYS.rateLimitRpm, value: 100, reason: 'DEFAULT' },
          { key: OPENFEATURE_QUOTA_KEYS.defaultTableMode, value: 'accurate', reason: 'DEFAULT' },
          { key: OPENFEATURE_QUOTA_KEYS.batchPageSize, value: 0, reason: 'DEFAULT' },
          { key: OPENFEATURE_QUOTA_KEYS.askMaxIterations, value: 5, reason: 'DEFAULT' },
        ])
      })

      const store = useFeatureFlagStore()
      await store.load()

      expect(store.maxFileSizeMb).toBe(50)
      expect(appMaxFileSizeMb.value).toBe(50)
      expect(store.maxPageCount).toBe(0)
      expect(appMaxPageCount.value).toBe(0)
      expect(store.maxPasteImageMb).toBe(10)
      expect(appMaxPasteImageMb.value).toBe(10)
      expect(store.rateLimitRpm).toBe(100)
      expect(store.defaultTableMode).toBe('accurate')
      expect(appDefaultTableMode.value).toBe('accurate')
      expect(store.batchPageSize).toBe(0)
      expect(store.askMaxIterations).toBe(5)

      await store.setIdentityContext({
        orgId: 'org-enterprise',
        userId: 'usr_alice',
        roles: ['admin'],
      })

      expect(store.maxFileSizeMb).toBe(200)
      expect(appMaxFileSizeMb.value).toBe(200)
      expect(store.maxPageCount).toBe(20)
      expect(appMaxPageCount.value).toBe(20)
      expect(store.maxPasteImageMb).toBe(30)
      expect(appMaxPasteImageMb.value).toBe(30)
      expect(store.rateLimitRpm).toBe(500)
      expect(store.defaultTableMode).toBe('fast')
      expect(appDefaultTableMode.value).toBe('fast')
      expect(store.batchPageSize).toBe(25)
      expect(store.askMaxIterations).toBe(10)
    })

    it('gates googleDrive behind both integrations.google_drive and rag.pipeline', async () => {
      mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'remote', ragPipelineEnabled: true })

      let ragEnabled = false
      vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
        ofrepJsonResponse([
          { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: ragEnabled, reason: 'TARGETING_MATCH' },
          { key: OPENFEATURE_FLAG_KEYS.googleDrive, value: true, reason: 'TARGETING_MATCH' },
        ]),
      )

      const store = useFeatureFlagStore()
      await store.load()
      expect(store.googleDriveEnabled).toBe(true)
      expect(store.isEnabled('googleDrive')).toBe(false)

      ragEnabled = true
      await store.reload()
      expect(store.isEnabled('googleDrive')).toBe(true)
    })
  })
})
