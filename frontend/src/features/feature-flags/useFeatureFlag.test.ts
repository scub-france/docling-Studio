import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { OPENFEATURE_FLAG_KEYS, registerAccessTokenProvider } from '@/shared/auth'
import { resetOpenFeatureClient } from './openfeatureClient'
import { useFeatureFlag, useFeatureFlagDetails } from './useFeatureFlag'
import { useFeatureFlagStore } from './store'

const mockApiFetch = vi.fn()
vi.mock('@/shared/api/http', () => ({
  apiFetch: (...args: unknown[]) => mockApiFetch(...args),
}))

describe('useFeatureFlag', () => {
  beforeEach(async () => {
    vi.restoreAllMocks()
    registerAccessTokenProvider(null)
    await resetOpenFeatureClient()
    setActivePinia(createPinia())
    mockApiFetch.mockReset()
  })

  afterEach(async () => {
    registerAccessTokenProvider(null)
    await resetOpenFeatureClient()
    vi.restoreAllMocks()
  })

  it('returns false before flags are loaded', () => {
    const flag = useFeatureFlag('chunking')
    expect(flag.value).toBe(false)
  })

  it('returns reactive value matching store state', () => {
    const store = useFeatureFlagStore()
    store.$patch({ loaded: true, engine: 'local' })

    const flag = useFeatureFlag('chunking')
    expect(flag.value).toBe(true)

    store.$patch({ engine: 'remote' })
    expect(flag.value).toBe(true)
  })

  it('useFeatureFlagDetails reacts to OFREP precondition metadata and tenant switches', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
      const body = JSON.parse(String(init?.body ?? '{}'))
      const isBeta = body?.context?.org_id === 'org-beta'
      return new Response(
        JSON.stringify({
          flags: isBeta
            ? [
                { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: true, reason: 'STATIC' },
                { key: OPENFEATURE_FLAG_KEYS.inspectMode, value: true, reason: 'TARGETING_MATCH' },
                {
                  key: OPENFEATURE_FLAG_KEYS.analysisEditor,
                  value: true,
                  reason: 'TARGETING_MATCH',
                },
              ]
            : [
                { key: OPENFEATURE_FLAG_KEYS.ragPipeline, value: true, reason: 'STATIC' },
                {
                  key: OPENFEATURE_FLAG_KEYS.inspectMode,
                  value: false,
                  reason: 'TARGETING_MATCH',
                },
                {
                  key: OPENFEATURE_FLAG_KEYS.analysisEditor,
                  value: false,
                  reason: 'PRECONDITION_FAILED',
                  metadata: { blockedBy: 'rag.inspect' },
                },
              ],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    })

    const store = useFeatureFlagStore()
    const editorEnabled = useFeatureFlag('analysisEditor')
    const editorDetails = useFeatureFlagDetails('analysisEditor')

    expect(editorDetails.value).toEqual({ value: false, reason: 'DEFAULT' })

    await store.load()
    expect(editorEnabled.value).toBe(false)
    expect(editorDetails.value).toEqual({
      value: false,
      reason: 'PRECONDITION_FAILED',
      blockedBy: 'rag.inspect',
    })

    await store.setIdentityContext({
      orgId: 'org-beta',
      userId: 'usr_charlie',
      roles: ['admin'],
    })
    expect(editorEnabled.value).toBe(true)
    expect(editorDetails.value).toEqual({
      value: true,
      reason: 'TARGETING_MATCH',
    })
  })
})
