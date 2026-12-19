// @vitest-environment jsdom
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  HOSTED_PROVIDERS,
  type HostedProvider,
  type HostedProviderView,
  type AskModelConfigView,
} from '../types'
import AskModelConfigSection from './AskModelConfigSection.vue'

const mockGet = vi.fn()
const mockPut = vi.fn()
vi.mock('../api', () => ({
  getAskModelConfig: () => mockGet(),
  putAskModelConfig: (body: unknown) => mockPut(body),
  resetAskModelConfig: vi.fn(),
  testLocalRuntime: vi.fn(),
  testProviderKey: vi.fn(),
}))
vi.mock('@/features/feature-flags', () => ({
  useFeatureFlagStore: () => ({ reload: vi.fn().mockResolvedValue(undefined) }),
}))

const hook = (name: string) => `[data-e2e="${name}"]`

function view(overrides: Partial<AskModelConfigView> = {}): AskModelConfigView {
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
    ollamaModel: 'qwen3:4b',
    tetraHost: 'http://localhost:11435',
    tetraModel: 'qwen3:4b',
    sources: {
      enabled: 'db',
      provider: 'db',
      ollamaHost: 'env',
      ollamaModel: 'env',
      tetraHost: 'env',
      tetraModel: 'env',
      customBaseUrl: 'env',
    },
    readOnly: false,
    diagnostics: { provenance: 'test', available: true },
    ...overrides,
  }
}

async function mountSection(saved = view()): Promise<VueWrapper> {
  mockGet.mockResolvedValue(saved)
  const wrapper = mount(AskModelConfigSection)
  await flushPromises()
  return wrapper
}

describe('AskModelConfigSection: what Ask uses (#468)', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockGet.mockReset()
    mockPut.mockReset()
  })

  it('says which provider Ask answers with, and marks its tile', async () => {
    const wrapper = await mountSection()

    expect(wrapper.get(hook('ask-model-in-use')).text()).toContain('Claude')
    expect(wrapper.get(hook('ask-model-in-use')).text()).toContain('anthropic-model')
    const tile = wrapper.get(hook('ask-model-config-provider-anthropic'))
    expect(tile.attributes('data-in-use')).toBe('true')
    expect(tile.attributes('aria-selected')).toBe('true')
    expect(wrapper.find(hook('ask-model-provider-in-use')).exists()).toBe(true)
  })

  it('shows another provider on click without changing what Ask uses', async () => {
    const wrapper = await mountSection()

    await wrapper.get(hook('ask-model-config-provider-mistral')).trigger('click')

    expect(wrapper.find(hook('ask-model-connector-mistral')).exists()).toBe(true)
    expect(wrapper.get(hook('ask-model-in-use')).text()).toContain('Claude')
    expect(wrapper.get(hook('ask-model-config-provider-anthropic')).attributes('data-in-use')).toBe(
      'true',
    )
    // Nothing to save: showing is not choosing.
    expect(wrapper.get(hook('ask-model-config-save')).attributes('disabled')).toBeDefined()
  })

  it('needs a key before a hosted provider can be used, then saves it as the one in use', async () => {
    const wrapper = await mountSection()
    mockPut.mockResolvedValue(view({ provider: 'mistral' }))
    await wrapper.get(hook('ask-model-config-provider-mistral')).trigger('click')

    const use = () => wrapper.get(hook('ask-model-provider-use'))
    expect(use().attributes('disabled')).toBeDefined()
    await wrapper.get(hook('ask-model-config-mistral-key')).setValue('sk-test-not-a-real-key')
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

    expect(wrapper.get(hook('ask-model-in-use')).classes()).toContain('in-use--off')
    await wrapper.get(hook('ask-model-provider-use')).trigger('click')
    await flushPromises()

    expect(mockPut.mock.calls[0][0]).toMatchObject({ provider: 'ollama', enabled: true })
  })

  it('puts the form back when using a provider is refused', async () => {
    const wrapper = await mountSection(view({ enabled: false, provider: 'ollama' }))
    mockPut.mockRejectedValue(new Error('400: ollama_model must not be empty'))

    await wrapper.get(hook('ask-model-config-provider-anthropic')).trigger('click')
    await wrapper.get(hook('ask-model-provider-use')).trigger('click')
    await flushPromises()

    expect(wrapper.get(hook('ask-model-config-save-error')).text()).toContain('ollama_model')
    expect(wrapper.get(hook('ask-model-config-save')).attributes('disabled')).toBeDefined()
  })
})
