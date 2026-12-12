// @vitest-environment jsdom
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  HOSTED_PROVIDERS,
  type HostedProvider,
  type HostedProviderView,
  type ReasoningConfigView,
} from '../types'
import ReasoningConfigSection from './ReasoningConfigSection.vue'

const mockGet = vi.fn()
const mockPut = vi.fn()
vi.mock('../api', () => ({
  getReasoningConfig: () => mockGet(),
  putReasoningConfig: (body: unknown) => mockPut(body),
  resetReasoningConfig: vi.fn(),
  testReasoningConnection: vi.fn(),
  testProviderKey: vi.fn(),
}))
vi.mock('@/features/feature-flags', () => ({
  useFeatureFlagStore: () => ({ reload: vi.fn().mockResolvedValue(undefined) }),
}))

const hook = (name: string) => `[data-e2e="${name}"]`

function view(overrides: Partial<ReasoningConfigView> = {}): ReasoningConfigView {
  const hosted = Object.fromEntries(
    HOSTED_PROVIDERS.map((provider) => [
      provider,
      { model: `${provider}-model`, modelSource: 'env', keySource: null },
    ]),
  ) as Record<HostedProvider, HostedProviderView>
  return {
    enabled: true,
    provider: 'anthropic',
    hosted: { ...hosted, anthropic: { ...hosted.anthropic, keySource: 'db' } },
    customBaseUrl: '',
    ollamaHost: 'http://localhost:11434',
    modelId: 'qwen3:4b',
    maxIterations: 5,
    sources: {
      enabled: 'db',
      ollamaHost: 'env',
      modelId: 'env',
      maxIterations: 'env',
      provider: 'db',
      customBaseUrl: 'env',
    },
    providerType: 'ollama',
    readOnly: false,
    diagnostics: { depsPresent: true, provenance: 'test', available: true },
    ...overrides,
  }
}

async function mountSection(saved = view()): Promise<VueWrapper> {
  mockGet.mockResolvedValue(saved)
  const wrapper = mount(ReasoningConfigSection)
  await flushPromises()
  return wrapper
}

describe('ReasoningConfigSection: what Ask uses (#468)', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockGet.mockReset()
    mockPut.mockReset()
  })

  it('says which provider Ask answers with, and marks its tile', async () => {
    const wrapper = await mountSection()

    expect(wrapper.get(hook('reasoning-in-use')).text()).toContain('Claude')
    expect(wrapper.get(hook('reasoning-in-use')).text()).toContain('anthropic-model')
    const tile = wrapper.get(hook('reasoning-config-provider-anthropic'))
    expect(tile.attributes('data-in-use')).toBe('true')
    expect(tile.attributes('aria-selected')).toBe('true')
    expect(wrapper.find(hook('reasoning-provider-in-use')).exists()).toBe(true)
  })

  it('shows another provider on click without changing what Ask uses', async () => {
    const wrapper = await mountSection()

    await wrapper.get(hook('reasoning-config-provider-mistral')).trigger('click')

    expect(wrapper.find(hook('reasoning-connector-mistral')).exists()).toBe(true)
    expect(wrapper.get(hook('reasoning-in-use')).text()).toContain('Claude')
    expect(wrapper.get(hook('reasoning-config-provider-anthropic')).attributes('data-in-use')).toBe(
      'true',
    )
    // Nothing to save: showing is not choosing.
    expect(wrapper.get(hook('reasoning-config-save')).attributes('disabled')).toBeDefined()
  })

  it('needs a key before a hosted provider can be used, then saves it as the one in use', async () => {
    const wrapper = await mountSection()
    mockPut.mockResolvedValue(view({ provider: 'mistral' }))
    await wrapper.get(hook('reasoning-config-provider-mistral')).trigger('click')

    const use = () => wrapper.get(hook('reasoning-provider-use'))
    expect(use().attributes('disabled')).toBeDefined()
    await wrapper.get(hook('reasoning-config-mistral-key')).setValue('sk-test-not-a-real-key')
    expect(use().attributes('disabled')).toBeUndefined()
    await use().trigger('click')
    await flushPromises()

    expect(mockPut).toHaveBeenCalledTimes(1)
    expect(mockPut.mock.calls[0][0]).toMatchObject({
      provider: 'mistral',
      enabled: true,
      apiKeys: { mistral: 'sk-test-not-a-real-key' },
    })
  })

  it('turns answers on when a provider is used while they are off', async () => {
    const wrapper = await mountSection(view({ enabled: false, provider: 'ollama' }))
    mockPut.mockResolvedValue(view({ provider: 'ollama' }))

    expect(wrapper.get(hook('reasoning-in-use')).classes()).toContain('in-use--off')
    await wrapper.get(hook('reasoning-provider-use')).trigger('click')
    await flushPromises()

    expect(mockPut.mock.calls[0][0]).toMatchObject({ provider: 'ollama', enabled: true })
  })

  it('puts the form back when using a provider is refused', async () => {
    const wrapper = await mountSection(view({ enabled: false, provider: 'ollama' }))
    mockPut.mockRejectedValue(new Error('400: model_id must not be empty'))

    await wrapper.get(hook('reasoning-config-provider-anthropic')).trigger('click')
    await wrapper.get(hook('reasoning-provider-use')).trigger('click')
    await flushPromises()

    expect(wrapper.get(hook('reasoning-config-save-error')).text()).toContain('model_id')
    expect(wrapper.get(hook('reasoning-config-save')).attributes('disabled')).toBeDefined()
  })
})
