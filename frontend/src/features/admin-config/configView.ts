/**
 * Between the wire shape of the reasoning config and the per-provider shape
 * the panel works with. The API names each local runtime's fields apart
 * (`ollamaHost`, `modelId`, `tetraHost`, `tetraModel`); the page keeps one
 * record per runtime, like `hosted`, so the components index by provider
 * instead of branching on it. The mapping lives here, once.
 */
import {
  DEFAULT_TETRA_HOST,
  DEFAULT_TETRA_MODEL,
  LOCAL_PROVIDERS,
  isLocal,
  type AskProvider,
  type LocalProvider,
  type LocalRuntimeSettings,
  type ReasoningConfigField,
  type ReasoningConfigUpdate,
  type ReasoningConfigView,
} from './types'

/** A value for each provider of a list. */
export function mapProviders<P extends AskProvider, T>(
  providers: readonly P[],
  value: (provider: P) => T,
): Record<P, T> {
  return Object.fromEntries(providers.map((provider) => [provider, value(provider)])) as Record<
    P,
    T
  >
}

/** The wire fields of each local runtime: Ollama's predate Tetra (#470), hence the names. */
export const LOCAL_FIELDS = {
  ollama: { host: 'ollamaHost', model: 'modelId' },
  tetra: { host: 'tetraHost', model: 'tetraModel' },
} as const satisfies Record<
  LocalProvider,
  { host: ReasoningConfigField; model: ReasoningConfigField }
>

type LocalUpdate = Pick<
  ReasoningConfigUpdate,
  'ollamaHost' | 'modelId' | 'tetraHost' | 'tetraModel'
>

/** What the form starts with; Tetra's are also what a server older than #470 implies. */
const LOCAL_DEFAULTS: Record<LocalProvider, LocalRuntimeSettings> = {
  ollama: { host: '', model: '' },
  tetra: { host: DEFAULT_TETRA_HOST, model: DEFAULT_TETRA_MODEL },
}

/** A fresh copy of the defaults, for a new form. */
export function createLocalDefaults(): Record<LocalProvider, LocalRuntimeSettings> {
  return mapProviders(LOCAL_PROVIDERS, (provider) => ({ ...LOCAL_DEFAULTS[provider] }))
}

/** Each local runtime's address and model, as the server holds them. */
export function readLocalSettings(
  view: ReasoningConfigView,
): Record<LocalProvider, LocalRuntimeSettings> {
  return mapProviders(LOCAL_PROVIDERS, (provider) => {
    const fields = LOCAL_FIELDS[provider]
    return {
      host: view[fields.host] ?? LOCAL_DEFAULTS[provider].host,
      model: view[fields.model] ?? LOCAL_DEFAULTS[provider].model,
    }
  })
}

/** The local runtimes of the form under their wire names, trimmed, for a save. */
export function buildLocalUpdate(local: Record<LocalProvider, LocalRuntimeSettings>): LocalUpdate {
  const update: Record<string, string> = {}
  for (const provider of LOCAL_PROVIDERS) {
    update[LOCAL_FIELDS[provider].host] = local[provider].host.trim()
    update[LOCAL_FIELDS[provider].model] = local[provider].model.trim()
  }
  return update as LocalUpdate
}

/** The model the server holds for a provider, local or hosted; '' when it has none. */
export function readSavedModel(view: ReasoningConfigView, provider: AskProvider): string {
  if (isLocal(provider)) return readLocalSettings(view)[provider].model
  return view.hosted?.[provider]?.model ?? ''
}
