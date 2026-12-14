/**
 * Between the wire shape of the Ask model config and the per-provider shape
 * the panel works with. The API names each local runtime's fields after it
 * (`ollamaHost`, `ollamaModel`, `tetraHost`, `tetraModel`); the page keeps one
 * record per runtime, like `hosted`, so the components index by provider
 * instead of branching on it.
 */
import {
  LOCAL_PROVIDERS,
  isLocal,
  type AskModelConfigUpdate,
  type AskModelConfigView,
  type AskProvider,
  type LocalProvider,
  type LocalRuntimeField,
  type LocalRuntimeSettings,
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

/** The wire name of a local runtime's address or model: `ollamaHost`, `tetraModel`… */
export const localField = (provider: LocalProvider, part: 'Host' | 'Model'): LocalRuntimeField =>
  `${provider}${part}`

/** An empty form; the server's values replace it on load. */
export function createLocalDefaults(): Record<LocalProvider, LocalRuntimeSettings> {
  return mapProviders(LOCAL_PROVIDERS, () => ({ host: '', model: '' }))
}

/** Each local runtime's address and model, as the server holds them. */
export function readLocalSettings(
  view: AskModelConfigView,
): Record<LocalProvider, LocalRuntimeSettings> {
  return mapProviders(LOCAL_PROVIDERS, (provider) => ({
    host: view[localField(provider, 'Host')],
    model: view[localField(provider, 'Model')],
  }))
}

/** The local runtimes of the form under their wire names, trimmed, for a save. */
export function buildLocalUpdate(
  local: Record<LocalProvider, LocalRuntimeSettings>,
): Record<LocalRuntimeField, string> {
  const update = {} as Pick<AskModelConfigUpdate, LocalRuntimeField>
  for (const provider of LOCAL_PROVIDERS) {
    update[localField(provider, 'Host')] = local[provider].host.trim()
    update[localField(provider, 'Model')] = local[provider].model.trim()
  }
  return update
}

/** The model the server holds for a provider, local or hosted; '' when it has none. */
export function readSavedModel(view: AskModelConfigView, provider: AskProvider): string {
  if (isLocal(provider)) return view[localField(provider, 'Model')]
  return view.hosted[provider].model
}
