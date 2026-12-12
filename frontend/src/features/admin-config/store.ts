import { defineStore } from 'pinia'
import { computed, reactive, ref } from 'vue'
import {
  getReasoningConfig,
  pullModel as requestPull,
  putReasoningConfig,
  resetReasoningConfig,
  testProviderKey,
  testReasoningConnection,
} from './api'
import {
  DEFAULT_TETRA_HOST,
  DEFAULT_TETRA_MODEL,
  HOSTED_PROVIDERS,
  type AskProvider,
  type HostedProvider,
  type LocalProvider,
  type PullStep,
  type ReasoningConfigUpdate,
  type ReasoningConfigView,
  type ReasoningProbeResult,
} from './types'
import { useFeatureFlagStore } from '@/features/feature-flags'

type ByHosted<T> = Record<HostedProvider, T>

const forEachHosted = <T>(value: (provider: HostedProvider) => T): ByHosted<T> =>
  Object.fromEntries(HOSTED_PROVIDERS.map((provider) => [provider, value(provider)])) as ByHosted<T>

/**
 * Admin runtime-config store (#317). Holds the server view plus an editable
 * form copy; `save`/`reset` re-sync the `feature-flags` store afterwards so
 * the sidebar and the Ask tab follow the reasoning toggle without a reload.
 *
 * A hosted provider (#464, #468) has a model and an API key; `custom` also
 * has an address. The key is write-only:
 * `form.apiKeys` holds what is typed, is sent on save and emptied; the server
 * never sends a key back, only where the one in effect comes from.
 *
 * A local runtime (Ollama, Tetra: #470) has an address and a model; its
 * address can be tested, and a model downloaded into it with progress.
 */
export const useAdminConfigStore = defineStore('admin-config', () => {
  const view = ref<ReasoningConfigView | null>(null)
  const form = reactive({
    enabled: false,
    ollamaHost: '',
    modelId: '',
    maxIterations: 5,
    provider: 'ollama' as AskProvider,
    models: forEachHosted(() => ''),
    customBaseUrl: '',
    tetraHost: DEFAULT_TETRA_HOST,
    tetraModel: DEFAULT_TETRA_MODEL,
    // What is typed in each key field: sent on save, never filled from the server.
    apiKeys: forEachHosted(() => ''),
    // The saved key of a provider is to be forgotten on save.
    forgetKeys: forEachHosted(() => false),
  })
  const loading = ref(false)
  const saving = ref(false)
  // The local runtime whose address is being tested, and the last answer of each.
  const testing = ref<LocalProvider | null>(null)
  const hostTests = reactive<Record<LocalProvider, ReasoningProbeResult | null>>({
    ollama: null,
    tetra: null,
  })
  // The download under way, or the last one: which runtime, which model, how far.
  const pull = reactive({
    provider: null as LocalProvider | null,
    model: '',
    running: false,
    step: null as PullStep | null,
    error: null as string | null,
    done: false,
  })
  let pullAbort: AbortController | null = null
  const loadError = ref<string | null>(null)
  const saveError = ref<string | null>(null)
  const keyTesting = ref<HostedProvider | null>(null)
  const keyTestResults = reactive(forEachHosted<ReasoningProbeResult | null>(() => null))

  const dirty = computed(() => {
    const saved = view.value
    if (!saved) return false
    return (
      form.enabled !== saved.enabled ||
      form.ollamaHost !== saved.ollamaHost ||
      form.modelId !== saved.modelId ||
      form.maxIterations !== saved.maxIterations ||
      form.provider !== saved.provider ||
      form.customBaseUrl !== (saved.customBaseUrl ?? '') ||
      form.tetraHost !== (saved.tetraHost ?? DEFAULT_TETRA_HOST) ||
      form.tetraModel !== (saved.tetraModel ?? DEFAULT_TETRA_MODEL) ||
      HOSTED_PROVIDERS.some(
        (provider) =>
          form.models[provider] !== modelOf(saved, provider) ||
          form.apiKeys[provider].trim() !== '' ||
          form.forgetKeys[provider],
      )
    )
  })

  function applyView(next: ReasoningConfigView): void {
    view.value = next
    form.enabled = next.enabled
    form.ollamaHost = next.ollamaHost
    form.modelId = next.modelId
    form.maxIterations = next.maxIterations
    form.provider = next.provider
    form.customBaseUrl = next.customBaseUrl ?? ''
    form.tetraHost = next.tetraHost ?? DEFAULT_TETRA_HOST
    form.tetraModel = next.tetraModel ?? DEFAULT_TETRA_MODEL
    for (const provider of HOSTED_PROVIDERS) {
      form.models[provider] = modelOf(next, provider)
      // A key is not kept in the page once it is on the server.
      form.apiKeys[provider] = ''
      form.forgetKeys[provider] = false
    }
  }

  async function load(): Promise<void> {
    loading.value = true
    loadError.value = null
    try {
      applyView(await getReasoningConfig())
    } catch (e) {
      loadError.value = e instanceof Error ? e.message : 'Failed to load reasoning config'
    } finally {
      loading.value = false
    }
  }

  /** What save says about a key: a new one, forget the saved one, or nothing. */
  function keyUpdate(provider: HostedProvider): string | undefined {
    const typed = form.apiKeys[provider].trim()
    if (typed) return typed
    return form.forgetKeys[provider] ? '' : undefined
  }

  function buildUpdate(): ReasoningConfigUpdate {
    const update: ReasoningConfigUpdate = {
      enabled: form.enabled,
      ollamaHost: form.ollamaHost.trim(),
      modelId: form.modelId.trim(),
      maxIterations: form.maxIterations,
      provider: form.provider,
      models: forEachHosted((provider) => form.models[provider].trim()),
      customBaseUrl: form.customBaseUrl.trim(),
      tetraHost: form.tetraHost.trim(),
      tetraModel: form.tetraModel.trim(),
    }
    const apiKeys: Partial<ByHosted<string>> = {}
    for (const provider of HOSTED_PROVIDERS) {
      const key = keyUpdate(provider)
      if (key !== undefined) apiKeys[provider] = key
    }
    // Only the keys typed or forgotten: an absent key keeps the saved one.
    if (Object.keys(apiKeys).length) update.apiKeys = apiKeys
    return update
  }

  async function save(): Promise<boolean> {
    saving.value = true
    saveError.value = null
    try {
      applyView(await putReasoningConfig(buildUpdate()))
    } catch (e) {
      saveError.value = e instanceof Error ? e.message : 'Failed to save reasoning config'
      return false
    } finally {
      saving.value = false
    }
    await useFeatureFlagStore().reload()
    return true
  }

  async function reset(): Promise<boolean> {
    saving.value = true
    saveError.value = null
    try {
      applyView(await resetReasoningConfig())
    } catch (e) {
      saveError.value = e instanceof Error ? e.message : 'Failed to reset reasoning config'
      return false
    } finally {
      saving.value = false
    }
    await useFeatureFlagStore().reload()
    return true
  }

  /** The address typed for a local runtime. */
  const hostFor = (provider: LocalProvider) =>
    (provider === 'tetra' ? form.tetraHost : form.ollamaHost).trim()

  /** Set the model of a local runtime in the form. */
  function setLocalModel(provider: LocalProvider, model: string): void {
    if (provider === 'tetra') form.tetraModel = model
    else form.modelId = model
  }

  /** Ask a local runtime, at the address typed, whether it answers and what it has. */
  async function testConnection(provider: LocalProvider = 'ollama'): Promise<void> {
    testing.value = provider
    hostTests[provider] = null
    try {
      hostTests[provider] = await testReasoningConnection(hostFor(provider))
    } catch (e) {
      hostTests[provider] = {
        reachable: false,
        models: [],
        error: e instanceof Error ? e.message : 'probe failed',
      }
    } finally {
      testing.value = null
    }
  }

  /**
   * Download `model` into a local runtime, following its progress. Once it is
   * there, it becomes the runtime's model in the form, and the runtime is
   * asked again what it has.
   */
  async function pullModel(provider: LocalProvider, model: string): Promise<void> {
    if (pull.running) return
    pullAbort = new AbortController()
    Object.assign(pull, { provider, model, running: true, step: null, error: null, done: false })
    try {
      const last = await requestPull(
        provider,
        hostFor(provider),
        model,
        (step) => {
          pull.step = step
        },
        pullAbort.signal,
      )
      // Done only when the runtime says so: a stream cut short is no success.
      if (last?.status !== 'success') pull.error = last?.error || 'the download ended early'
      else {
        pull.done = true
        setLocalModel(provider, model)
      }
    } catch (e) {
      // A cancel is no error: the bar just goes.
      if (!pullAbort.signal.aborted) pull.error = e instanceof Error ? e.message : 'download failed'
    } finally {
      pull.running = false
      pullAbort = null
    }
    if (pull.done) await testConnection(provider)
  }

  /** Stop the download under way. */
  function cancelPull(): void {
    pullAbort?.abort()
    Object.assign(pull, { provider: null, model: '', step: null, error: null, done: false })
  }

  /** Check the key typed for a provider, or, when the field is empty, the one in effect. */
  async function testKey(provider: HostedProvider): Promise<void> {
    keyTesting.value = provider
    keyTestResults[provider] = null
    try {
      keyTestResults[provider] = await testProviderKey(
        provider,
        form.models[provider].trim(),
        form.apiKeys[provider].trim() || undefined,
        provider === 'custom' ? form.customBaseUrl.trim() || undefined : undefined,
      )
    } catch (e) {
      keyTestResults[provider] = {
        reachable: false,
        models: [],
        error: e instanceof Error ? e.message : 'probe failed',
      }
    } finally {
      keyTesting.value = null
    }
  }

  return {
    view,
    form,
    dirty,
    loading,
    saving,
    testing,
    hostTests,
    pull,
    loadError,
    saveError,
    keyTesting,
    keyTestResults,
    load,
    save,
    reset,
    testConnection,
    pullModel,
    cancelPull,
    setLocalModel,
    testKey,
  }
})

/** The model the server holds for a hosted provider. */
function modelOf(view: ReasoningConfigView, provider: HostedProvider): string {
  return view.hosted?.[provider]?.model ?? ''
}
