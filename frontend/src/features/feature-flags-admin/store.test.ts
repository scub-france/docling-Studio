import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useFeatureFlagStore } from '@/features/feature-flags'
import {
  deleteFeatureFlagOverrides,
  fetchFeatureFlagsAdmin,
  upsertFeatureFlagOverride,
} from './api'
import { useFeatureFlagsAdminStore } from './store'
import type { FeatureFlagAdminView } from './types'

vi.mock('./api', () => ({
  fetchFeatureFlagsAdmin: vi.fn(),
  upsertFeatureFlagOverride: vi.fn(),
  deleteFeatureFlagOverrides: vi.fn(),
}))

function makeView(overrides: Partial<FeatureFlagAdminView> = {}): FeatureFlagAdminView {
  return {
    readOnly: false,
    canEditGlobal: false,
    allowedOrgId: 'org-alpha',
    knownOrgs: ['org-alpha'],
    knownUsers: ['usr_alice', 'usr_bob'],
    capabilities: { reasoning_runner: false, ingestion: false, graph: false },
    target: { scopeType: 'org', orgId: 'org-alpha', userId: '' },
    flags: [
      {
        key: 'ui.disclaimer_banner',
        valueType: 'boolean',
        defaultValue: false,
        envDefaultValue: false,
        description: 'Display disclaimer banner',
        legacyEnvVar: 'DISCLAIMER_BANNER_ENABLED',
        preconditions: [],
        requiredCapability: null,
        allowedValues: null,
        minValue: null,
        maxValue: null,
        configuredValue: false,
        configuredSource: 'env',
        effectiveValue: false,
        effectiveReason: 'STATIC',
        blockedBy: null,
        scopeOverrideValue: null,
        overrideCounts: { global: 0, org: 0, user: 0 },
      },
      {
        key: 'limits.max_file_size_mb',
        valueType: 'integer',
        defaultValue: 50,
        envDefaultValue: 50,
        description: 'Max upload size in MB',
        legacyEnvVar: 'MAX_FILE_SIZE_MB',
        preconditions: [],
        requiredCapability: null,
        allowedValues: null,
        minValue: 0,
        maxValue: null,
        configuredValue: 20,
        configuredSource: 'org_db',
        effectiveValue: 20,
        effectiveReason: 'TARGETING_MATCH',
        blockedBy: null,
        scopeOverrideValue: 20,
        overrideCounts: { global: 0, org: 1, user: 0 },
      },
    ],
    overrides: [],
    ...overrides,
  }
}

describe('useFeatureFlagsAdminStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('loads admin view and counts active scope overrides', async () => {
    vi.mocked(fetchFeatureFlagsAdmin).mockResolvedValueOnce(makeView())

    const store = useFeatureFlagsAdminStore()
    await store.load()

    expect(fetchFeatureFlagsAdmin).toHaveBeenCalledWith(undefined)
    expect(store.view?.allowedOrgId).toBe('org-alpha')
    expect(store.activeScopeOverrideCount).toBe(1)
    expect(store.loadError).toBeNull()
  })

  it('saves an override and reloads live OpenFeature flags', async () => {
    const initial = makeView()
    const updated = makeView({
      flags: [
        {
          ...initial.flags[0],
          configuredValue: true,
          configuredSource: 'org_db',
          effectiveValue: true,
          scopeOverrideValue: true,
        },
        initial.flags[1],
      ],
    })
    vi.mocked(fetchFeatureFlagsAdmin).mockResolvedValueOnce(initial)
    vi.mocked(upsertFeatureFlagOverride).mockResolvedValueOnce(updated)

    const flagStore = useFeatureFlagStore()
    const reloadSpy = vi.spyOn(flagStore, 'reload').mockResolvedValue()

    const store = useFeatureFlagsAdminStore()
    await store.load()
    const ok = await store.saveOverride('ui.disclaimer_banner', true)

    expect(ok).toBe(true)
    expect(upsertFeatureFlagOverride).toHaveBeenCalledWith({
      scopeType: 'org',
      orgId: 'org-alpha',
      userId: '',
      flagKey: 'ui.disclaimer_banner',
      value: true,
    })
    expect(reloadSpy).toHaveBeenCalledTimes(1)
    expect(store.activeScopeOverrideCount).toBe(2)
  })

  it('clears a single override and resets the current scope', async () => {
    const initial = makeView()
    const cleared = makeView({
      flags: [
        initial.flags[0],
        { ...initial.flags[1], configuredValue: 50, scopeOverrideValue: null },
      ],
    })
    vi.mocked(fetchFeatureFlagsAdmin).mockResolvedValueOnce(initial)
    vi.mocked(deleteFeatureFlagOverrides).mockResolvedValue(cleared)

    const flagStore = useFeatureFlagStore()
    const reloadSpy = vi.spyOn(flagStore, 'reload').mockResolvedValue()

    const store = useFeatureFlagsAdminStore()
    await store.load()

    expect(await store.clearOverride('limits.max_file_size_mb')).toBe(true)
    expect(deleteFeatureFlagOverrides).toHaveBeenCalledWith({
      scopeType: 'org',
      orgId: 'org-alpha',
      userId: '',
      flagKey: 'limits.max_file_size_mb',
    })

    expect(await store.resetCurrentScope()).toBe(true)
    expect(deleteFeatureFlagOverrides).toHaveBeenLastCalledWith({
      scopeType: 'org',
      orgId: 'org-alpha',
      userId: '',
    })
    expect(reloadSpy).toHaveBeenCalledTimes(2)
  })

  it('blocks writes when user scope has no userId or deployment is read-only', async () => {
    vi.mocked(fetchFeatureFlagsAdmin).mockResolvedValueOnce(
      makeView({
        target: { scopeType: 'user', orgId: 'org-alpha', userId: '' },
      }),
    )

    const store = useFeatureFlagsAdminStore()
    await store.load()

    expect(await store.saveOverride('ui.disclaimer_banner', true)).toBe(false)
    expect(store.saveError).toContain('User ID')
    expect(upsertFeatureFlagOverride).not.toHaveBeenCalled()

    store.view = makeView({ readOnly: true })
    expect(await store.saveOverride('ui.disclaimer_banner', true)).toBe(false)
    expect(upsertFeatureFlagOverride).not.toHaveBeenCalled()
  })
})
