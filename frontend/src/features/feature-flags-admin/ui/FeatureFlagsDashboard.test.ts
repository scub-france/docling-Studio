// @vitest-environment jsdom
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { appLocale } from '@/shared/appConfig'
import {
  deleteFeatureFlagOverrides,
  fetchFeatureFlagsAdmin,
  upsertFeatureFlagOverride,
} from '../api'
import type { FeatureFlagAdminView } from '../types'
import FeatureFlagsDashboard from './FeatureFlagsDashboard.vue'

vi.mock('../api', () => ({
  fetchFeatureFlagsAdmin: vi.fn(),
  upsertFeatureFlagOverride: vi.fn(),
  deleteFeatureFlagOverrides: vi.fn(),
}))

function sampleView(overrides: Partial<FeatureFlagAdminView> = {}): FeatureFlagAdminView {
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
        key: 'rag.pipeline',
        valueType: 'boolean',
        defaultValue: true,
        envDefaultValue: true,
        description: 'Expose the RAG pipeline surface.',
        legacyEnvVar: 'RAG_PIPELINE_ENABLED',
        preconditions: [],
        requiredCapability: null,
        allowedValues: null,
        minValue: null,
        maxValue: null,
        configuredValue: false,
        configuredSource: 'org_db',
        effectiveValue: false,
        effectiveReason: 'TARGETING_MATCH',
        blockedBy: null,
        scopeOverrideValue: false,
        overrideCounts: { global: 0, org: 1, user: 0 },
      },
      {
        key: 'rag.inspect',
        valueType: 'boolean',
        defaultValue: true,
        envDefaultValue: true,
        description: 'Enable Inspect mode.',
        legacyEnvVar: 'INSPECT_MODE_ENABLED',
        preconditions: [{ flag: 'rag.pipeline', equals: true }],
        requiredCapability: null,
        allowedValues: null,
        minValue: null,
        maxValue: null,
        configuredValue: true,
        configuredSource: 'env',
        effectiveValue: false,
        effectiveReason: 'PRECONDITION_FAILED',
        blockedBy: 'rag.pipeline',
        scopeOverrideValue: null,
        overrideCounts: { global: 0, org: 0, user: 0 },
      },
      {
        key: 'limits.max_file_size_mb',
        valueType: 'integer',
        defaultValue: 50,
        envDefaultValue: 50,
        description: 'Maximum PDF upload file size in MB.',
        legacyEnvVar: 'MAX_FILE_SIZE_MB',
        preconditions: [],
        requiredCapability: null,
        allowedValues: null,
        minValue: 0,
        maxValue: null,
        configuredValue: 50,
        configuredSource: 'env',
        effectiveValue: 50,
        effectiveReason: 'STATIC',
        blockedBy: null,
        scopeOverrideValue: null,
        overrideCounts: { global: 0, org: 0, user: 0 },
      },
      {
        key: 'conversion.default_table_mode',
        valueType: 'string',
        defaultValue: 'accurate',
        envDefaultValue: 'accurate',
        description: 'Default table extraction mode.',
        legacyEnvVar: 'DEFAULT_TABLE_MODE',
        preconditions: [],
        requiredCapability: null,
        allowedValues: ['accurate', 'fast'],
        minValue: null,
        maxValue: null,
        configuredValue: 'accurate',
        configuredSource: 'env',
        effectiveValue: 'accurate',
        effectiveReason: 'STATIC',
        blockedBy: null,
        scopeOverrideValue: null,
        overrideCounts: { global: 0, org: 0, user: 0 },
      },
    ],
    overrides: [],
    ...overrides,
  }
}

describe('FeatureFlagsDashboard', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
    const store = new Map<string, string>()
    Object.defineProperty(window, 'localStorage', {
      configurable: true,
      writable: true,
      value: {
        getItem: (key: string) => store.get(key) ?? null,
        setItem: (key: string, value: string) => store.set(key, value),
        removeItem: (key: string) => store.delete(key),
        clear: () => store.clear(),
      },
    })
    vi.clearAllMocks()
  })

  it('hides Global tab and locks organization for org-scoped admins, and surfaces blocked badges', async () => {
    vi.mocked(fetchFeatureFlagsAdmin).mockResolvedValueOnce(sampleView())

    const wrapper = mount(FeatureFlagsDashboard)
    await flushPromises()

    expect(wrapper.find('[data-e2e="scope-tab-global"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="locked-org-badge"]').text()).toContain('org-alpha')
    expect(wrapper.find('[data-e2e="flag-blocked-rag.inspect"]').text()).toContain('rag.pipeline')
    expect(wrapper.find('[data-e2e="flag-group-surfaces"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="flag-group-quotas"]').exists()).toBe(true)
  })

  it('shows Global tab for superadmin and supports filtering and numeric quota updates', async () => {
    const initial = sampleView({
      canEditGlobal: true,
      allowedOrgId: null,
      target: { scopeType: 'global', orgId: '', userId: '' },
    })
    vi.mocked(fetchFeatureFlagsAdmin).mockResolvedValueOnce(initial)
    vi.mocked(upsertFeatureFlagOverride).mockResolvedValueOnce(initial)

    const wrapper = mount(FeatureFlagsDashboard)
    await flushPromises()

    expect(wrapper.find('[data-e2e="scope-tab-global"]').exists()).toBe(true)

    await wrapper.find('[data-e2e="filter-pill-quotas"]').trigger('click')
    expect(wrapper.find('[data-e2e="flag-row-rag.pipeline"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="flag-row-limits.max_file_size_mb"]').exists()).toBe(true)

    const input = wrapper.find('[data-e2e="flag-input-limits.max_file_size_mb"]')
    await input.setValue('25')
    await wrapper.find('[data-e2e="flag-row-limits.max_file_size_mb"] form').trigger('submit')
    await flushPromises()

    expect(upsertFeatureFlagOverride).toHaveBeenCalledWith({
      scopeType: 'global',
      orgId: '',
      userId: '',
      flagKey: 'limits.max_file_size_mb',
      value: 25,
    })
  })

  it('supports inline two-step scope reset and single-override clearing', async () => {
    const initial = sampleView()
    vi.mocked(fetchFeatureFlagsAdmin).mockResolvedValueOnce(initial)
    vi.mocked(deleteFeatureFlagOverrides).mockResolvedValue(initial)

    const wrapper = mount(FeatureFlagsDashboard)
    await flushPromises()

    await wrapper.find('[data-e2e="flag-clear-rag.pipeline"]').trigger('click')
    await flushPromises()
    expect(deleteFeatureFlagOverrides).toHaveBeenCalledWith({
      scopeType: 'org',
      orgId: 'org-alpha',
      userId: '',
      flagKey: 'rag.pipeline',
    })

    await wrapper.find('[data-e2e="reset-scope-btn"]').trigger('click')
    await wrapper.find('[data-e2e="reset-scope-confirm"]').trigger('click')
    await flushPromises()
    expect(deleteFeatureFlagOverrides).toHaveBeenLastCalledWith({
      scopeType: 'org',
      orgId: 'org-alpha',
      userId: '',
    })
  })

  it('folds and unfolds individual categories and supports Collapse all / Expand all', async () => {
    vi.mocked(fetchFeatureFlagsAdmin).mockResolvedValueOnce(sampleView())

    const wrapper = mount(FeatureFlagsDashboard)
    await flushPromises()

    const surfacesToggle = wrapper.find('[data-e2e="flag-group-toggle-surfaces"]')
    const surfacesBody = wrapper.find('[data-e2e="flag-group-body-surfaces"]')
    expect(surfacesToggle.attributes('aria-expanded')).toBe('true')
    expect(surfacesBody.attributes('style') ?? '').not.toContain('display: none')

    await surfacesToggle.trigger('click')
    expect(surfacesToggle.attributes('aria-expanded')).toBe('false')
    expect(surfacesToggle.text()).toContain('1 overridden · 1 blocked')
    expect(surfacesBody.attributes('style')).toContain('display: none')

    const toggleAll = wrapper.find('[data-e2e="flag-groups-toggle-all"]')
    expect(toggleAll.text()).toContain('Collapse all')
    await toggleAll.trigger('click')
    expect(wrapper.find('[data-e2e="flag-group-toggle-quotas"]').attributes('aria-expanded')).toBe(
      'false',
    )
    expect(toggleAll.text()).toContain('Expand all')

    await toggleAll.trigger('click')
    expect(surfacesToggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('[data-e2e="flag-group-toggle-quotas"]').attributes('aria-expanded')).toBe(
      'true',
    )
  })
})
