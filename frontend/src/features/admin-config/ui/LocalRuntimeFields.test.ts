// @vitest-environment jsdom
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAdminConfigStore } from '../store'
import type { PullStep, ReasoningConfigView, ReasoningProbeResult } from '../types'
import LocalRuntimeFields from './LocalRuntimeFields.vue'

const mockTest = vi.fn<(host: string) => Promise<ReasoningProbeResult>>()
const mockPull = vi.fn()
vi.mock('../api', () => ({
  getReasoningConfig: vi.fn(),
  putReasoningConfig: vi.fn(),
  resetReasoningConfig: vi.fn(),
  testProviderKey: vi.fn(),
  testReasoningConnection: (host: string) => mockTest(host),
  pullModel: (...args: unknown[]) => mockPull(...args),
}))
vi.mock('@/features/feature-flags', () => ({
  useFeatureFlagStore: () => ({ reload: vi.fn().mockResolvedValue(undefined) }),
}))

const hook = (name: string) => `[data-e2e="${name}"]`

const VIEW = {
  enabled: true,
  provider: 'ollama',
  hosted: {},
  customBaseUrl: '',
  ollamaHost: 'http://localhost:11434',
  modelId: 'qwen3:4b',
  tetraHost: 'http://localhost:11435',
  tetraModel: 'qwen3:4b',
  maxIterations: 5,
  sources: {
    enabled: 'env',
    ollamaHost: 'env',
    modelId: 'env',
    maxIterations: 'env',
    provider: 'env',
    customBaseUrl: 'env',
    tetraHost: 'env',
    tetraModel: 'env',
  },
  providerType: 'ollama',
  readOnly: false,
  diagnostics: { depsPresent: true, provenance: 'test', available: true },
} as ReasoningConfigView

async function mountFor(provider: 'ollama' | 'tetra'): Promise<VueWrapper> {
  const store = useAdminConfigStore()
  store.view = VIEW
  store.form.local.ollama = { host: VIEW.ollamaHost, model: VIEW.modelId }
  store.form.local.tetra = { host: VIEW.tetraHost!, model: VIEW.tetraModel! }
  const wrapper = mount(LocalRuntimeFields, { props: { provider } })
  await flushPromises()
  return wrapper
}

describe('LocalRuntimeFields (#470)', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockTest.mockReset()
    mockPull.mockReset()
  })

  it('asks the runtime at its address on opening, and guides when nothing answers', async () => {
    mockTest.mockResolvedValue({ reachable: false, models: [], error: 'Connection refused' })

    const wrapper = await mountFor('tetra')

    expect(mockTest).toHaveBeenCalledWith('http://localhost:11435')
    const guide = wrapper.get(hook('reasoning-local-tetra-guide'))
    expect(guide.text()).toContain('llvq serve')
    expect(guide.text()).toContain('install.sh')
    expect(wrapper.get(hook('reasoning-local-tetra-download')).attributes('href')).toContain(
      'llvq-tetra',
    )
    expect(wrapper.find(hook('reasoning-local-tetra-models')).exists()).toBe(false)
  })

  it('offers the recommended models when it answers, marking what is installed', async () => {
    mockTest.mockResolvedValue({ reachable: true, models: ['qwen3:4b'], error: null })

    const wrapper = await mountFor('ollama')

    expect(wrapper.find(hook('reasoning-local-ollama-guide')).exists()).toBe(false)
    expect(wrapper.get(hook('reasoning-local-model-qwen3:4b')).text()).not.toContain('Download')
    expect(wrapper.find(hook('reasoning-local-pull-gemma3:4b')).exists()).toBe(true)
  })

  it('downloads a model with progress, then picks it and asks the runtime again', async () => {
    mockTest.mockResolvedValueOnce({ reachable: true, models: [], error: null })
    let step: (s: PullStep) => void = () => {}
    let finish: (s: PullStep) => void = () => {}
    mockPull.mockImplementation(
      (_request, onStep: (s: PullStep) => void) =>
        new Promise<PullStep>((resolve) => {
          step = onStep
          finish = resolve
        }),
    )
    const wrapper = await mountFor('tetra')

    await wrapper.get(hook('reasoning-local-pull-qwen3:8b')).trigger('click')
    expect(mockPull.mock.calls[0][0]).toEqual({
      provider: 'tetra',
      host: 'http://localhost:11435',
      model: 'qwen3:8b',
    })
    step({ status: 'pulling', total: 200, completed: 50, error: null })
    await flushPromises()
    expect(wrapper.get('[role="progressbar"]').attributes('aria-valuenow')).toBe('25')

    mockTest.mockResolvedValueOnce({ reachable: true, models: ['qwen3:8b'], error: null })
    const done = { status: 'success', total: null, completed: null, error: null }
    step(done)
    finish(done)
    await flushPromises()

    expect(useAdminConfigStore().form.local.tetra.model).toBe('qwen3:8b')
    expect(mockTest).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[role="progressbar"]').exists()).toBe(false)
  })

  it('says why a download stopped', async () => {
    mockTest.mockResolvedValue({ reachable: true, models: [], error: null })
    mockPull.mockResolvedValue({
      status: 'error',
      total: null,
      completed: null,
      error: 'disk full',
    })
    const wrapper = await mountFor('ollama')

    await wrapper.get(hook('reasoning-local-pull-qwen3:4b')).trigger('click')
    await flushPromises()

    expect(wrapper.get(hook('reasoning-local-pull-error')).text()).toContain('disk full')
    expect(useAdminConfigStore().form.local.ollama.model).toBe('qwen3:4b')
  })

  it('does not take a stream that stops early for a success', async () => {
    mockTest.mockResolvedValue({ reachable: true, models: [], error: null })
    mockPull.mockResolvedValue({ status: 'pulling', total: 10, completed: 3, error: null })
    const wrapper = await mountFor('tetra')

    await wrapper.get(hook('reasoning-local-pull-qwen3:8b')).trigger('click')
    await flushPromises()

    expect(wrapper.find(hook('reasoning-local-pull-error')).exists()).toBe(true)
    expect(useAdminConfigStore().form.local.tetra.model).toBe('qwen3:4b')
  })
})
