import { OpenFeature } from '@openfeature/web-sdk'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  OPENFEATURE_FLAG_KEYS,
  OPENFEATURE_QUOTA_KEYS,
  registerAccessTokenProvider,
} from '@/shared/auth'
import {
  evaluateOpenFeatureFlags,
  hasReadyOpenFeatureProvider,
  readOpenFeatureSnapshot,
  resetOpenFeatureClient,
  resolveOfrepBaseUrl,
  toEvaluationContext,
  updateOpenFeatureIdentity,
} from './openfeatureClient'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('openfeatureClient', () => {
  beforeEach(async () => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    registerAccessTokenProvider(null)
    await resetOpenFeatureClient()
  })

  afterEach(async () => {
    registerAccessTokenProvider(null)
    await resetOpenFeatureClient()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('resolves OFREP baseUrl from window.location.origin when available and localhost fallback in Node', () => {
    expect(resolveOfrepBaseUrl()).toBe('http://localhost:3000/api')

    vi.stubGlobal('window', { location: { origin: 'https://studio.acme.example' } })
    expect(resolveOfrepBaseUrl()).toBe('https://studio.acme.example/api')
  })

  it('calls POST /api/ofrep/v1/evaluate/flags and omits Authorization when no token is present', async () => {
    vi.stubGlobal('window', { location: { origin: 'https://studio.acme.example' } })
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      jsonResponse({
        flags: [
          { key: OPENFEATURE_FLAG_KEYS.studioMode, value: false, reason: 'DEFAULT' },
          { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: true, reason: 'STATIC' },
        ],
      }),
    )

    const snapshot = await evaluateOpenFeatureFlags()

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe('/api/ofrep/v1/evaluate/flags')
    expect(init?.method).toBe('POST')

    const headers = init?.headers as Record<string, string>
    expect(headers['Content-Type']).toContain('application/json')
    expect(headers['Authorization']).toBeUndefined()

    const parsedBody = JSON.parse(String(init?.body))
    expect(parsedBody).toEqual({
      context: {
        targetingKey: 'org:default',
        org_id: 'default',
        user_id: 'system',
        roles: [],
      },
    })

    expect(snapshot.available).toBe(true)
    if (snapshot.available) {
      expect(snapshot.flags.studioMode.value).toBe(false)
      expect(snapshot.flags.ragPipeline.value).toBe(true)
      expect(snapshot.flags.ragPipeline.reason).toBe('STATIC')
    }
  })

  it('forwards Authorization: Bearer <token> from resolveAccessToken()', async () => {
    registerAccessTokenProvider(async () => 'jwt-token-org-acme')
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      jsonResponse({
        flags: [
          {
            key: OPENFEATURE_FLAG_KEYS.analysisEditor,
            value: true,
            reason: 'TARGETING_MATCH',
          },
        ],
      }),
    )

    const snapshot = await evaluateOpenFeatureFlags()

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, init] = fetchSpy.mock.calls[0]
    expect(url).toBe('/api/ofrep/v1/evaluate/flags')
    const headers = init?.headers as Record<string, string>
    expect(headers['Authorization']).toBe('Bearer jwt-token-org-acme')
    expect(snapshot.available).toBe(true)
    if (snapshot.available) {
      expect(snapshot.flags.analysisEditor).toMatchObject({
        key: 'analysis.editor',
        value: true,
        reason: 'TARGETING_MATCH',
      })
    }
  })

  it('surfaces PRECONDITION_FAILED reason and blockedBy metadata from OFREP evaluation', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
      jsonResponse({
        flags: [
          { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: true, reason: 'STATIC' },
          { key: OPENFEATURE_FLAG_KEYS.inspectMode, value: false, reason: 'TARGETING_MATCH' },
          {
            key: OPENFEATURE_FLAG_KEYS.analysisEditor,
            value: false,
            reason: 'PRECONDITION_FAILED',
            variant: 'precondition_blocked',
            metadata: { blockedBy: 'rag.inspect' },
          },
        ],
      }),
    )

    const snapshot = await evaluateOpenFeatureFlags()
    expect(snapshot.available).toBe(true)
    if (snapshot.available) {
      expect(snapshot.flags.analysisEditor).toEqual({
        key: 'analysis.editor',
        value: false,
        reason: 'PRECONDITION_FAILED',
        variant: 'precondition_blocked',
        blockedBy: 'rag.inspect',
        inPayload: true,
      })
    }
  })

  it('updates OpenFeature context and re-evaluates flags on updateOpenFeatureIdentity()', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
      const body = JSON.parse(String(init?.body ?? '{}'))
      const isBeta = body?.context?.org_id === 'org-beta'
      return jsonResponse({
        flags: [
          {
            key: OPENFEATURE_FLAG_KEYS.ragPipeline,
            value: !isBeta,
            reason: isBeta ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_FLAG_KEYS.studioMode,
            value: isBeta,
            reason: isBeta ? 'TARGETING_MATCH' : 'DEFAULT',
          },
        ],
      })
    })

    const initial = await evaluateOpenFeatureFlags()
    expect(initial.available).toBe(true)
    if (initial.available) {
      expect(initial.flags.ragPipeline.value).toBe(true)
      expect(initial.flags.studioMode.value).toBe(false)
    }

    registerAccessTokenProvider(() => 'beta-admin-jwt')
    await updateOpenFeatureIdentity({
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
      'Bearer beta-admin-jwt',
    )

    const updated = readOpenFeatureSnapshot()
    expect(updated.available).toBe(true)
    if (updated.available) {
      expect(updated.flags.ragPipeline.value).toBe(false)
      expect(updated.flags.studioMode.value).toBe(true)
    }

    await updateOpenFeatureIdentity(null)
    expect(OpenFeature.getContext()).toEqual(toEvaluationContext(null))
  })

  it('returns { available: false } on 404, 401, non-JSON 200, or network failure without throwing', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response('Not Found', { status: 404 }))
      .mockResolvedValueOnce(new Response('Unauthorized', { status: 401 }))
      .mockResolvedValueOnce(
        new Response('<html>SPA fallback</html>', {
          status: 200,
          headers: { 'Content-Type': 'text/html' },
        }),
      )
      .mockRejectedValueOnce(new Error('ECONNREFUSED'))

    for (let i = 0; i < 4; i++) {
      const res = await evaluateOpenFeatureFlags()
      expect(res).toEqual({ available: false })
      expect(hasReadyOpenFeatureProvider()).toBe(false)
    }
    expect(fetchSpy).toHaveBeenCalledTimes(4)
  })

  it('evaluates all 7 new boolean switches and 7 typed quota/variant flags across identity updates', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
      const body = JSON.parse(String(init?.body ?? '{}'))
      const isEnterprise = body?.context?.org_id === 'org-enterprise'
      return jsonResponse({
        flags: [
          {
            key: OPENFEATURE_FLAG_KEYS.chunking,
            value: !isEnterprise,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_FLAG_KEYS.ingestion,
            value: isEnterprise,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'CAPABILITY_UNAVAILABLE',
            ...(isEnterprise ? {} : { metadata: { blockedBy: 'capability:ingestion' } }),
          },
          {
            key: OPENFEATURE_FLAG_KEYS.graphView,
            value: isEnterprise,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_FLAG_KEYS.analysisJsonImport,
            value: isEnterprise,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_FLAG_KEYS.pasteImage,
            value: !isEnterprise,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_FLAG_KEYS.adminConfigWrite,
            value: isEnterprise,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_FLAG_KEYS.disclaimer,
            value: !isEnterprise,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'STATIC',
          },
          {
            key: OPENFEATURE_QUOTA_KEYS.maxFileSizeMb,
            value: isEnterprise ? 200 : 50,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_QUOTA_KEYS.maxPageCount,
            value: isEnterprise ? 20 : 0,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_QUOTA_KEYS.maxPasteImageMb,
            value: isEnterprise ? 25 : 10,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_QUOTA_KEYS.rateLimitRpm,
            value: isEnterprise ? 600 : 100,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_QUOTA_KEYS.defaultTableMode,
            value: isEnterprise ? 'fast' : 'accurate',
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_QUOTA_KEYS.batchPageSize,
            value: isEnterprise ? 50 : 0,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
          {
            key: OPENFEATURE_QUOTA_KEYS.askMaxIterations,
            value: isEnterprise ? 12 : 5,
            reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
          },
        ],
      })
    })

    const initial = await evaluateOpenFeatureFlags()
    expect(initial.available).toBe(true)
    if (initial.available) {
      expect(initial.flags.chunking.value).toBe(true)
      expect(initial.flags.ingestion).toMatchObject({
        key: 'ingestion.enabled',
        value: false,
        reason: 'CAPABILITY_UNAVAILABLE',
        blockedBy: 'capability:ingestion',
        inPayload: true,
      })
      expect(initial.flags.graphView.value).toBe(false)
      expect(initial.flags.analysisJsonImport.value).toBe(false)
      expect(initial.flags.pasteImage.value).toBe(true)
      expect(initial.flags.adminConfigWrite.value).toBe(false)
      expect(initial.flags.disclaimer.value).toBe(true)

      expect(initial.quotas.maxFileSizeMb.value).toBe(50)
      expect(initial.quotas.maxPageCount.value).toBe(0)
      expect(initial.quotas.maxPasteImageMb.value).toBe(10)
      expect(initial.quotas.rateLimitRpm.value).toBe(100)
      expect(initial.quotas.defaultTableMode.value).toBe('accurate')
      expect(initial.quotas.batchPageSize.value).toBe(0)
      expect(initial.quotas.askMaxIterations.value).toBe(5)
    }

    await updateOpenFeatureIdentity({
      orgId: 'org-enterprise',
      userId: 'usr_dana',
      roles: ['admin'],
    })

    const updated = readOpenFeatureSnapshot()
    expect(updated.available).toBe(true)
    if (updated.available) {
      expect(updated.flags.chunking.value).toBe(false)
      expect(updated.flags.ingestion.value).toBe(true)
      expect(updated.flags.graphView.value).toBe(true)
      expect(updated.flags.analysisJsonImport.value).toBe(true)
      expect(updated.flags.pasteImage.value).toBe(false)
      expect(updated.flags.adminConfigWrite.value).toBe(true)
      expect(updated.flags.disclaimer.value).toBe(false)

      expect(updated.quotas.maxFileSizeMb).toMatchObject({
        key: 'limits.max_file_size_mb',
        value: 200,
        reason: 'TARGETING_MATCH',
        inPayload: true,
      })
      expect(updated.quotas.maxPageCount.value).toBe(20)
      expect(updated.quotas.maxPasteImageMb.value).toBe(25)
      expect(updated.quotas.rateLimitRpm.value).toBe(600)
      expect(updated.quotas.defaultTableMode.value).toBe('fast')
      expect(updated.quotas.batchPageSize.value).toBe(50)
      expect(updated.quotas.askMaxIterations.value).toBe(12)
    }
  })
})
