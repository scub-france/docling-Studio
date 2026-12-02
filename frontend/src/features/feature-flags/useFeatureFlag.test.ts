import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import {
  OPENFEATURE_FLAG_KEYS,
  OPENFEATURE_QUOTA_KEYS,
  registerAccessTokenProvider,
} from '@/shared/auth'
import { resetOpenFeatureClient } from './openfeatureClient'
import { useFeatureFlag, useFeatureFlagDetails, useFeatureQuota } from './useFeatureFlag'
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

  it('reacts to all 7 new boolean switches and typed tenant quotas across setIdentityContext', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      maxFileSizeMb: 50,
      maxPageCount: 0,
    })

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
      const body = JSON.parse(String(init?.body ?? '{}'))
      const isEnterprise = body?.context?.org_id === 'org-enterprise'
      return new Response(
        JSON.stringify({
          flags: [
            {
              key: OPENFEATURE_FLAG_KEYS.chunking,
              value: !isEnterprise,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_FLAG_KEYS.ingestion,
              value: isEnterprise,
              reason: 'TARGETING_MATCH',
            },
            { key: OPENFEATURE_FLAG_KEYS.disclaimer, value: !isEnterprise, reason: 'STATIC' },
            {
              key: OPENFEATURE_FLAG_KEYS.graphView,
              value: isEnterprise,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_FLAG_KEYS.analysisJsonImport,
              value: isEnterprise,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_FLAG_KEYS.pasteImage,
              value: !isEnterprise,
              reason: 'TARGETING_MATCH',
            },
            {
              key: OPENFEATURE_FLAG_KEYS.adminConfigWrite,
              value: isEnterprise,
              reason: 'TARGETING_MATCH',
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
              key: OPENFEATURE_QUOTA_KEYS.defaultTableMode,
              value: isEnterprise ? 'fast' : 'accurate',
              reason: isEnterprise ? 'TARGETING_MATCH' : 'DEFAULT',
            },
          ],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    })

    const store = useFeatureFlagStore()
    const chunking = useFeatureFlag('chunking')
    const ingestion = useFeatureFlag('ingestion')
    const disclaimer = useFeatureFlag('disclaimer')
    const graphView = useFeatureFlag('graphView')
    const analysisJsonImport = useFeatureFlag('analysisJsonImport')
    const pasteImage = useFeatureFlag('pasteImage')
    const adminConfigWrite = useFeatureFlag('adminConfigWrite')

    const maxFileSizeMb = useFeatureQuota('maxFileSizeMb')
    const maxPageCount = useFeatureQuota('maxPageCount')
    const defaultTableMode = useFeatureQuota('defaultTableMode')

    await store.load()
    expect(chunking.value).toBe(true)
    expect(ingestion.value).toBe(false)
    expect(disclaimer.value).toBe(true)
    expect(graphView.value).toBe(false)
    expect(analysisJsonImport.value).toBe(false)
    expect(pasteImage.value).toBe(true)
    expect(adminConfigWrite.value).toBe(false)
    expect(maxFileSizeMb.value).toBe(50)
    expect(maxPageCount.value).toBe(0)
    expect(defaultTableMode.value).toBe('accurate')

    await store.setIdentityContext({
      orgId: 'org-enterprise',
      userId: 'usr_alice',
      roles: ['admin'],
    })
    expect(chunking.value).toBe(false)
    expect(ingestion.value).toBe(true)
    expect(disclaimer.value).toBe(false)
    expect(graphView.value).toBe(true)
    expect(analysisJsonImport.value).toBe(true)
    expect(pasteImage.value).toBe(false)
    expect(adminConfigWrite.value).toBe(true)
    expect(maxFileSizeMb.value).toBe(200)
    expect(maxPageCount.value).toBe(20)
    expect(defaultTableMode.value).toBe('fast')
  })
})
