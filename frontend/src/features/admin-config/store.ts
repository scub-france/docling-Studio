import { defineStore } from 'pinia'
import { computed, reactive, ref } from 'vue'
import { toErrorMessage } from '@/shared/api/errorMessage'
import {
  getAskModelConfig,
  pullModel as requestPull,
  putAskModelConfig,
  resetAskModelConfig,
  testLocalRuntime,
  testProviderKey,
} from './api'
import {
  buildLocalUpdate,
  createLocalDefaults,
  mapProviders,
  readLocalSettings,
  readSavedModel,
} from './configView'
import {
  HOSTED_PROVIDERS,
  LOCAL_PROVIDERS,
  isLocal,
  type AskProvider,
  type HostedProvider,
  type LocalProvider,
  type PullStep,
  type AskModelConfigUpdate,
  type AskModelConfigView,
  type AskModelProbeResult,
} from './types'
import { useFeatureFlagStore } from '@/features/feature-flags'

type ByHosted<T> = Record<HostedProvider, T>

const mapHosted = <T>(value: (provider: HostedProvider) => T): ByHosted<T> =>
  mapProviders(HOSTED_PROVIDERS, value)

/** A probe that could not be made, shown like a probe that failed. */
const toFailedProbe = (e: unknown): AskModelProbeResult => ({
  reachable: false,
  models: [],
  error: toErrorMessage(e, 'probe failed'),
})

/** Run a probe and keep its answer, or its failure, under `provider`. */
async function recordProbe<P extends string>(
  results: Record<P, AskModelProbeResult | null>,
  provider: P,
  probe: () => Promise<AskModelProbeResult>,
): Promise<void> {
  results[provider] = null
  try {
    results[provider] = await probe()
  } catch (e) {
    results[provider] = toFailedProbe(e)
  }
}

/**
 * Admin runtime-config store (#317). Holds the server view plus an editable
 * form copy; `save`/`reset` re-sync the `feature-flags` store afterwards so
 * the Ask tab follows the answer-model toggle without a reload.
 *
 * A hosted provider (#464, #468) has a model and an API key; `custom` also
 * has an address. The key is write-only:
 * `form.apiKeys` holds what is typed, is sent on save and emptied; the server
 * never sends a key back, only where the one in effect comes from.
 *
 * A local runtime (Ollama, Tetra: #470) has an address and a model, kept in
 * `form.local` by runtime; its address can be tested, and a model downloaded
 * into it with progress.
 */
export const useAdminConfigStore = defineStore('admin-config', () => {
  const view = ref<AskModelConfigView | null>(null)
  const form = reactive({
    enabled: false,
    provider: 'ollama' as AskProvider,
    // Each local runtime's address and model, by runtime.
    local: createLocalDefaults(),
    models: mapHosted(() => ''),
    customBaseUrl: '',
    // What is typed in each key field: sent on save, never filled from the server.
    apiKeys: mapHosted(() => ''),
    // The saved key of a provider is to be forgotten on save.
    forgetKeys: mapHosted(() => false),
  })
  const loading = ref(false)
  const saving = ref(false)
  // The local runtime whose address is being tested, and the last answer of each.
  const testing = ref<LocalProvider | null>(null)
  const hostTests = reactive(mapProviders(LOCAL_PROVIDERS, (): AskModelProbeResult | null => null))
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
  const keyTestResults = reactive(mapHosted((): AskModelProbeResult | null => null))

  const dirty = computed(() => {
    const saved = view.value
    if (!saved) return false
    return sharedChanged(saved) || localChanged(saved) || hostedChanged(saved)
  })

  /** The fields that belong to no provider in particular. */
  function sharedChanged(saved: AskModelConfigView): boolean {
    return (
      form.enabled !== saved.enabled ||
      form.provider !== saved.provider ||
      form.customBaseUrl !== saved.customBaseUrl
    )
  }

  function localChanged(saved: AskModelConfigView): boolean {
    const local = readLocalSettings(saved)
    return LOCAL_PROVIDERS.some(
      (provider) =>
        form.local[provider].host !== local[provider].host ||
        form.local[provider].model !== local[provider].model,
    )
  }

  function hostedChanged(saved: AskModelConfigView): boolean {
    return HOSTED_PROVIDERS.some(
      (provider) =>
        form.models[provider] !== readSavedModel(saved, provider) ||
        form.apiKeys[provider].trim() !== '' ||
        form.forgetKeys[provider],
    )
  }

  function applyView(next: AskModelConfigView): void {
    view.value = next
    form.enabled = next.enabled
    form.provider = next.provider
    form.customBaseUrl = next.customBaseUrl
    const local = readLocalSettings(next)
    for (const provider of LOCAL_PROVIDERS) Object.assign(form.local[provider], local[provider])
    for (const provider of HOSTED_PROVIDERS) {
      form.models[provider] = readSavedModel(next, provider)
      // A key is not kept in the page once it is on the server.
      form.apiKeys[provider] = ''
      form.forgetKeys[provider] = false
    }
  }

  async function load(): Promise<void> {
    loading.value = true
    loadError.value = null
    try {
      applyView(await getAskModelConfig())
    } catch (e) {
      loadError.value = toErrorMessage(e, 'Failed to load the Ask model config')
    } finally {
      loading.value = false
    }
  }

  /** What save says about a key: a new one, forget the saved one, or nothing. */
  function resolveKeyUpdate(provider: HostedProvider): string | undefined {
    const typed = form.apiKeys[provider].trim()
    if (typed) return typed
    return form.forgetKeys[provider] ? '' : undefined
  }

  /** Only the keys typed or forgotten: an absent key keeps the saved one. */
  function buildKeyUpdates(): Pick<AskModelConfigUpdate, 'apiKeys'> {
    const apiKeys: Partial<ByHosted<string>> = {}
    for (const provider of HOSTED_PROVIDERS) {
      const key = resolveKeyUpdate(provider)
      if (key !== undefined) apiKeys[provider] = key
    }
    return Object.keys(apiKeys).length ? { apiKeys } : {}
  }

  function buildUpdate(): AskModelConfigUpdate {
    return {
      enabled: form.enabled,
      provider: form.provider,
      ...buildLocalUpdate(form.local),
      models: mapHosted((provider) => form.models[provider].trim()),
      customBaseUrl: form.customBaseUrl.trim(),
      ...buildKeyUpdates(),
    }
  }

  /** Write to the server, then follow it; false when it refused, with the reason in `saveError`. */
  async function write(call: () => Promise<AskModelConfigView>, failure: string): Promise<boolean> {
    saving.value = true
    saveError.value = null
    try {
      applyView(await call())
    } catch (e) {
      saveError.value = toErrorMessage(e, failure)
      return false
    } finally {
      saving.value = false
    }
    await useFeatureFlagStore().reload()
    return true
  }

  const save = (): Promise<boolean> =>
    write(() => putAskModelConfig(buildUpdate()), 'Failed to save the Ask model config')

  const reset = (): Promise<boolean> =>
    write(resetAskModelConfig, 'Failed to reset the Ask model config')

  /**
   * The provider has what a call needs, from what is saved or typed: a local
   * runtime a model; `custom` an address and a model; any other hosted one a
   * key typed, or one in effect that is not being forgotten.
   */
  function canUse(provider: AskProvider): boolean {
    if (isLocal(provider)) return form.local[provider].model.trim() !== ''
    if (provider === 'custom')
      return form.customBaseUrl.trim() !== '' && form.models.custom.trim() !== ''
    const typed = form.apiKeys[provider].trim() !== ''
    const saved = Boolean(view.value?.hosted[provider].keySource) && !form.forgetKeys[provider]
    return typed || saved
  }

  /** Ask a local runtime, at the address typed, whether it answers and what it has. */
  async function testConnection(provider: LocalProvider = 'ollama'): Promise<void> {
    testing.value = provider
    await recordProbe(hostTests, provider, () => testLocalRuntime(form.local[provider].host.trim()))
    testing.value = null
  }

  /**
   * Download `model` into a local runtime, following its progress. Once it is
   * there, it becomes the runtime's model in the form, and the runtime is
   * asked again what it has.
   */
  async function pullModel(provider: LocalProvider, model: string): Promise<void> {
    if (pull.running) return
    const abort = new AbortController()
    pullAbort = abort
    Object.assign(pull, { provider, model, running: true, step: null, error: null, done: false })
    try {
      const host = form.local[provider].host.trim()
      const onStep = (step: PullStep) => {
        pull.step = step
      }
      finishPull(
        provider,
        model,
        await requestPull({ provider, host, model }, onStep, abort.signal),
      )
    } catch (e) {
      // A cancel is no error: the bar just goes.
      if (!abort.signal.aborted) pull.error = toErrorMessage(e, 'download failed')
    } finally {
      pull.running = false
      pullAbort = null
    }
    if (pull.done) await testConnection(provider)
  }

  /** Done only when the runtime says so: a stream cut short is no success. */
  function finishPull(provider: LocalProvider, model: string, last: PullStep | null): void {
    if (last?.status !== 'success') {
      pull.error = last?.error || 'the download ended early'
      return
    }
    pull.done = true
    form.local[provider].model = model
  }

  /** Stop the download under way. */
  function cancelPull(): void {
    pullAbort?.abort()
    Object.assign(pull, { provider: null, model: '', step: null, error: null, done: false })
  }

  /** Check the key typed for a provider, or, when the field is empty, the one in effect. */
  async function testKey(provider: HostedProvider): Promise<void> {
    keyTesting.value = provider
    await recordProbe(keyTestResults, provider, () =>
      testProviderKey(
        provider,
        form.models[provider].trim(),
        form.apiKeys[provider].trim() || undefined,
        provider === 'custom' ? form.customBaseUrl.trim() || undefined : undefined,
      ),
    )
    keyTesting.value = null
  }

  function clear(): void {
    cancelPull()
    view.value = null
    form.enabled = false
    form.provider = 'ollama'
    const localDefaults = createLocalDefaults()
    for (const provider of LOCAL_PROVIDERS) {
      Object.assign(form.local[provider], localDefaults[provider])
      hostTests[provider] = null
    }
    for (const provider of HOSTED_PROVIDERS) {
      form.models[provider] = ''
      form.apiKeys[provider] = ''
      form.forgetKeys[provider] = false
      keyTestResults[provider] = null
    }
    form.customBaseUrl = ''
    loading.value = false
    saving.value = false
    testing.value = null
    keyTesting.value = null
    loadError.value = null
    saveError.value = null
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
    clear,
    canUse,
    testConnection,
    pullModel,
    cancelPull,
    testKey,
  }
})
