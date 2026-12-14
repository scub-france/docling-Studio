import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useAdminConfigStore } from './store'
import {
  HOSTED_PROVIDERS,
  type HostedProvider,
  type HostedProviderView,
  type ReasoningConfigView,
} from './types'
import type { ConfigSource } from '@/shared/types'

const mockGet = vi.fn()
const mockPut = vi.fn()
const mockReset = vi.fn()
const mockTest = vi.fn()
const mockTestKey = vi.fn()
vi.mock('./api', () => ({
  testProviderKey: (...args: unknown[]) => mockTestKey(...args),
  getReasoningConfig: (...args: unknown[]) => mockGet(...args),
  putReasoningConfig: (...args: unknown[]) => mockPut(...args),
  resetReasoningConfig: (...args: unknown[]) => mockReset(...args),
  testReasoningConnection: (...args: unknown[]) => mockTest(...args),
}))

const mockReload = vi.fn()
vi.mock('../feature-flags/store', () => ({
  useFeatureFlagStore: () => ({ reload: mockReload }),
}))

const ENV_SOURCES: ReasoningConfigView['sources'] = {
  enabled: 'env',
  ollamaHost: 'env',
  modelId: 'env',
  maxIterations: 'env',
  provider: 'env',
  customBaseUrl: 'env',
}

const DEFAULT_MODELS: Record<HostedProvider, string> = {
  anthropic: 'claude-opus-5-5',
  openai: 'gpt-5-mini',
  mistral: 'mistral-medium-latest',
  gemini: 'gemini-flash-latest',
  openrouter: 'openrouter/auto',
  groq: 'openai/gpt-oss-120b',
  deepseek: 'deepseek-chat',
  custom: '',
}

/** Every hosted provider at its default model; `keys` says which have a key, and where from. */
function hosted(
  keys: Partial<Record<HostedProvider, ConfigSource>> = {},
): Record<HostedProvider, HostedProviderView> {
  return Object.fromEntries(
    HOSTED_PROVIDERS.map((provider) => [
      provider,
      { model: DEFAULT_MODELS[provider], modelSource: 'env', keySource: keys[provider] ?? null },
    ]),
  ) as Record<HostedProvider, HostedProviderView>
}

function makeView(overrides: Partial<ReasoningConfigView> = {}): ReasoningConfigView {
  return {
    enabled: false,
    provider: 'ollama',
    hosted: hosted(),
    customBaseUrl: '',
    ollamaHost: 'http://env-host:11434',
    modelId: 'env-model:7b',
    maxIterations: 5,
    sources: ENV_SOURCES,
    providerType: 'ollama',
    readOnly: false,
    diagnostics: { depsPresent: true, provenance: 'docling-agent 0.6.0 from /x', available: false },
    ...overrides,
  }
}

describe('useAdminConfigStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockGet.mockReset()
    mockPut.mockReset()
    mockReset.mockReset()
    mockTest.mockReset()
    mockTestKey.mockReset()
    mockReload.mockReset()
    mockReload.mockResolvedValue(undefined)
  })

  describe('load', () => {
    it('populates the view and mirrors it into the form', async () => {
      mockGet.mockResolvedValue(makeView({ enabled: true, modelId: 'granite3.3:8b' }))
      const store = useAdminConfigStore()

      await store.load()

      expect(store.view?.modelId).toBe('granite3.3:8b')
      expect(store.form.enabled).toBe(true)
      expect(store.form.local.ollama.model).toBe('granite3.3:8b')
      expect(store.loadError).toBeNull()
      expect(store.dirty).toBe(false)
    })

    it('surfaces a load error and keeps the view empty', async () => {
      mockGet.mockRejectedValue(new Error('503: down'))
      const store = useAdminConfigStore()

      await store.load()

      expect(store.view).toBeNull()
      expect(store.loadError).toBe('503: down')
    })
  })

  describe('dirty', () => {
    it('is false without a view, true once the form diverges', async () => {
      const store = useAdminConfigStore()
      expect(store.dirty).toBe(false)

      mockGet.mockResolvedValue(makeView())
      await store.load()
      expect(store.dirty).toBe(false)

      store.form.maxIterations = 9
      expect(store.dirty).toBe(true)
    })
  })

  describe('save', () => {
    it('PUTs the trimmed form, applies the response, reloads feature flags', async () => {
      mockGet.mockResolvedValue(makeView())
      const saved = makeView({
        enabled: true,
        ollamaHost: 'http://new:11434',
        sources: { ...ENV_SOURCES, enabled: 'db', ollamaHost: 'db' },
      })
      mockPut.mockResolvedValue(saved)
      const store = useAdminConfigStore()
      await store.load()

      store.form.enabled = true
      store.form.local.ollama.host = '  http://new:11434  '
      const ok = await store.save()

      expect(ok).toBe(true)
      expect(mockPut).toHaveBeenCalledWith({
        enabled: true,
        ollamaHost: 'http://new:11434',
        modelId: 'env-model:7b',
        maxIterations: 5,
        provider: 'ollama',
        models: DEFAULT_MODELS,
        customBaseUrl: '',
        // A server older than Tetra (#470) sends no address: the defaults go back.
        tetraHost: 'http://localhost:11435',
        tetraModel: 'qwen3:4b',
      })
      expect(store.view?.sources.enabled).toBe('db')
      expect(mockReload).toHaveBeenCalledTimes(1)
      expect(store.saveError).toBeNull()
    })

    it('surfaces the save error and does not reload feature flags', async () => {
      mockGet.mockResolvedValue(makeView())
      mockPut.mockRejectedValue(new Error('400: max_iterations must be between 1 and 20'))
      const store = useAdminConfigStore()
      await store.load()

      const ok = await store.save()

      expect(ok).toBe(false)
      expect(store.saveError).toContain('max_iterations')
      expect(mockReload).not.toHaveBeenCalled()
    })
  })

  describe('reset', () => {
    it('applies the env view and reloads feature flags', async () => {
      mockGet.mockResolvedValue(
        makeView({
          enabled: true,
          sources: { enabled: 'db', ollamaHost: 'db', modelId: 'db', maxIterations: 'db' },
        }),
      )
      mockReset.mockResolvedValue(makeView())
      const store = useAdminConfigStore()
      await store.load()

      const ok = await store.reset()

      expect(ok).toBe(true)
      expect(store.form.enabled).toBe(false)
      expect(store.view?.sources.enabled).toBe('env')
      expect(mockReload).toHaveBeenCalledTimes(1)
    })

    it('surfaces a 403 on read-only deployments', async () => {
      mockGet.mockResolvedValue(makeView({ readOnly: true }))
      mockReset.mockRejectedValue(new Error('403: read-only'))
      const store = useAdminConfigStore()
      await store.load()

      const ok = await store.reset()

      expect(ok).toBe(false)
      expect(store.saveError).toContain('403')
      expect(mockReload).not.toHaveBeenCalled()
    })
  })

  describe('testConnection', () => {
    it('probes the trimmed form host and stores the result', async () => {
      mockGet.mockResolvedValue(makeView())
      mockTest.mockResolvedValue({ reachable: true, models: ['a:7b', 'b:8b'], error: null })
      const store = useAdminConfigStore()
      await store.load()

      store.form.local.ollama.host = ' http://probe:11434 '
      await store.testConnection()

      expect(mockTest).toHaveBeenCalledWith('http://probe:11434')
      expect(store.hostTests.ollama?.reachable).toBe(true)
      expect(store.hostTests.ollama?.models).toEqual(['a:7b', 'b:8b'])
    })

    it('maps a thrown probe error onto an unreachable result', async () => {
      mockTest.mockRejectedValue(new Error('400: ollama_host must be an http(s) URL'))
      const store = useAdminConfigStore()

      await store.testConnection()

      expect(store.hostTests.ollama?.reachable).toBe(false)
      expect(store.hostTests.ollama?.error).toContain('http(s)')
    })
  })

  describe('Claude as the answer model (#464)', () => {
    const KEY = 'sk-ant-test-not-a-real-key'

    it('sends the typed key once, then forgets it', async () => {
      mockGet.mockResolvedValue(makeView())
      mockPut.mockResolvedValue(
        makeView({ enabled: true, provider: 'anthropic', hosted: hosted({ anthropic: 'db' }) }),
      )
      const store = useAdminConfigStore()
      await store.load()

      store.form.provider = 'anthropic'
      store.form.apiKeys.anthropic = `  ${KEY} `
      expect(store.dirty).toBe(true)
      await store.save()

      expect(mockPut.mock.calls[0][0]).toMatchObject({
        provider: 'anthropic',
        models: { anthropic: 'claude-opus-5-5' },
        apiKeys: { anthropic: KEY },
      })
      // The key does not stay in the page once it is on the server.
      expect(store.form.apiKeys.anthropic).toBe('')
      expect(store.view?.hosted?.anthropic?.keySource).toBe('db')
      expect(store.dirty).toBe(false)
    })

    it('leaves the saved key alone when none is typed', async () => {
      const saved = makeView({ provider: 'anthropic', hosted: hosted({ anthropic: 'db' }) })
      mockGet.mockResolvedValue(saved)
      mockPut.mockResolvedValue(saved)
      const store = useAdminConfigStore()
      await store.load()

      store.form.models.anthropic = 'claude-haiku-5-5'
      await store.save()

      expect(mockPut.mock.calls[0][0]).not.toHaveProperty('apiKeys')
      expect(mockPut.mock.calls[0][0].models.anthropic).toBe('claude-haiku-5-5')
    })

    it('asks the server to forget the saved key', async () => {
      const saved = makeView({ provider: 'anthropic', hosted: hosted({ anthropic: 'db' }) })
      mockGet.mockResolvedValue(saved)
      mockPut.mockResolvedValue(makeView({ provider: 'anthropic' }))
      const store = useAdminConfigStore()
      await store.load()

      store.form.forgetKeys.anthropic = true
      expect(store.dirty).toBe(true)
      await store.save()

      expect(mockPut.mock.calls[0][0].apiKeys).toEqual({ anthropic: '' })
      expect(store.form.forgetKeys.anthropic).toBe(false)
    })

    it('tests the typed key, or the one in effect when the field is empty', async () => {
      mockGet.mockResolvedValue(
        makeView({ provider: 'anthropic', hosted: hosted({ anthropic: 'env' }) }),
      )
      mockTestKey.mockResolvedValue({ reachable: true, models: ['Claude Opus 5.5'], error: null })
      const store = useAdminConfigStore()
      await store.load()

      await store.testKey('anthropic')
      expect(mockTestKey).toHaveBeenLastCalledWith(
        'anthropic',
        'claude-opus-5-5',
        undefined,
        undefined,
      )

      store.form.apiKeys.anthropic = KEY
      await store.testKey('anthropic')
      expect(mockTestKey).toHaveBeenLastCalledWith('anthropic', 'claude-opus-5-5', KEY, undefined)
      expect(store.keyTestResults.anthropic?.reachable).toBe(true)
      expect(store.keyTestResults.openai).toBeNull()
    })

    it('turns a failed test request into a result', async () => {
      mockGet.mockResolvedValue(makeView({ provider: 'anthropic' }))
      mockTestKey.mockRejectedValue(new Error('403: read-only'))
      const store = useAdminConfigStore()
      await store.load()

      await store.testKey('openai')

      expect(store.keyTestResults.openai).toEqual({
        reachable: false,
        models: [],
        error: '403: read-only',
      })
      expect(store.keyTesting).toBeNull()
    })

    it('keeps a key per provider, and sends only the one that was typed', async () => {
      const saved = makeView({ provider: 'anthropic', hosted: hosted({ anthropic: 'db' }) })
      mockGet.mockResolvedValue(saved)
      mockPut.mockResolvedValue(makeView({ provider: 'openai', hosted: hosted({ openai: 'db' }) }))
      const store = useAdminConfigStore()
      await store.load()

      store.form.provider = 'openai'
      store.form.models.openai = ' gpt-x '
      store.form.apiKeys.openai = 'sk-test-openai-not-a-real-key'
      await store.save()

      const body = mockPut.mock.calls[0][0]
      expect(body).toMatchObject({
        provider: 'openai',
        models: { openai: 'gpt-x' },
        apiKeys: { openai: 'sk-test-openai-not-a-real-key' },
      })
      // Claude's saved key is left as it is.
      expect(body.apiKeys).not.toHaveProperty('anthropic')
      expect(store.form.apiKeys.openai).toBe('')
    })
  })

  describe('canUse', () => {
    it('needs a model for a local runtime, a key for a hosted one, an address for custom', async () => {
      mockGet.mockResolvedValue(makeView({ hosted: hosted({ openai: 'env' }) }))
      const store = useAdminConfigStore()
      await store.load()

      expect(store.canUse('ollama')).toBe(true)
      store.form.local.tetra.model = ' '
      expect(store.canUse('tetra')).toBe(false)

      // A key in effect counts, until it is being forgotten; a typed key always does.
      expect(store.canUse('openai')).toBe(true)
      store.form.forgetKeys.openai = true
      expect(store.canUse('openai')).toBe(false)
      expect(store.canUse('mistral')).toBe(false)
      store.form.apiKeys.mistral = 'sk-test-not-a-real-key'
      expect(store.canUse('mistral')).toBe(true)

      expect(store.canUse('custom')).toBe(false)
      store.form.customBaseUrl = 'http://llm:8000/v1'
      store.form.models.custom = 'm'
      expect(store.canUse('custom')).toBe(true)
    })
  })

  describe('a local runtime (#470)', () => {
    it("tracks Tetra's address and model apart from Ollama's, and saves them under their wire names", async () => {
      mockGet.mockResolvedValue(makeView())
      mockPut.mockResolvedValue(makeView())
      const store = useAdminConfigStore()
      await store.load()

      store.form.local.tetra.host = ' http://tetra:11435 '
      expect(store.dirty).toBe(true)
      await store.save()

      expect(mockPut.mock.calls[0][0]).toMatchObject({
        ollamaHost: 'http://env-host:11434',
        modelId: 'env-model:7b',
        tetraHost: 'http://tetra:11435',
        tetraModel: 'qwen3:4b',
      })
    })
  })

  describe("a server of one's own (#468)", () => {
    it('saves its address and checks it there, without a key', async () => {
      mockGet.mockResolvedValue(makeView())
      mockPut.mockResolvedValue(
        makeView({ provider: 'custom', customBaseUrl: 'http://llm:8000/v1' }),
      )
      mockTestKey.mockResolvedValue({ reachable: true, models: ['m'], error: null })
      const store = useAdminConfigStore()
      await store.load()

      store.form.provider = 'custom'
      store.form.customBaseUrl = ' http://llm:8000/v1 '
      store.form.models.custom = 'm'
      expect(store.dirty).toBe(true)
      await store.testKey('custom')
      await store.save()

      expect(mockTestKey).toHaveBeenLastCalledWith('custom', 'm', undefined, 'http://llm:8000/v1')
      expect(mockPut.mock.calls[0][0]).toMatchObject({
        provider: 'custom',
        customBaseUrl: 'http://llm:8000/v1',
        models: { custom: 'm' },
      })
      expect(store.form.customBaseUrl).toBe('http://llm:8000/v1')
    })
  })
})
