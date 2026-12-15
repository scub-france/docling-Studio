import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import {
  fetchHealth,
  type AskAvailability,
  type ConversionEngine,
  type DeploymentMode,
  type HealthResponse,
} from './api'
import { appMaxFileSizeMb, appMaxPageCount } from '../../shared/appConfig'

export type FeatureFlag =
  | 'chunking'
  | 'disclaimer'
  | 'ingestion'
  | 'ask'
  | 'askPanel'
  | 'chat'
  | 'studioMode'
  | 'ragPipeline'
  | 'inspectMode'
  | 'linkedMode'
  | 'analysisEditor'
  | 'sampleDocument'

interface FeatureFlagDef {
  description: string
  isEnabled: (ctx: FeatureFlagContext) => boolean
}

interface FeatureFlagContext {
  engine: ConversionEngine | null
  deploymentMode: DeploymentMode | null
  ingestionAvailable: boolean
  askVisible: boolean
  askLevel: AskAvailability
  chatVisible: boolean
  chatLevel: AskAvailability
  studioModeEnabled: boolean
  ragPipelineEnabled: boolean
  inspectModeEnabled: boolean
  linkedModeEnabled: boolean
  analysisEditorEnabled: boolean
  sampleDocumentEnabled: boolean
}

const featureRegistry: Record<FeatureFlag, FeatureFlagDef> = {
  chunking: {
    description: 'Document chunking for RAG preparation',
    isEnabled: (ctx) => ctx.engine !== null,
  },
  disclaimer: {
    description: 'Show shared-instance disclaimer banner',
    isEnabled: (ctx) => ctx.deploymentMode === 'huggingface',
  },
  ingestion: {
    description: 'OpenSearch ingestion pipeline (embedding + vector indexing)',
    isEnabled: (ctx) => ctx.ingestionAvailable,
  },
  ask: {
    // ASK_MODE=visible on the backend. Gates every Ask surface, including
    // its section in Settings, where the model that writes answers is set.
    description: 'Ask shown in the UI at all (ASK_MODE, hidden by default)',
    isEnabled: (ctx) => ctx.askVisible,
  },
  askPanel: {
    // The Ask panel of an analysis (#462): shown when ASK_MODE shows Ask and
    // the backend can at least point at the sections (`askLevel` is `find`
    // or `answer`). `off` hides the button instead of leading to a 503.
    description: 'Ask panel of an analysis (ASK_MODE visible, askLevel not off)',
    isEnabled: (ctx) => ctx.askVisible && ctx.askLevel !== 'off',
  },
  chat: {
    // The Chat tab (#483): its door in the sidebar and its routes. Shown when
    // CHAT_MODE shows it and the backend can run a turn; `off` (no ranker, a
    // read-only deployment) hides the door instead of leading to a 503.
    description: 'Chat tab (CHAT_MODE visible, chatLevel not off)',
    isEnabled: (ctx) => ctx.chatVisible && ctx.chatLevel !== 'off',
  },
  // 0.6.1 — Surface master flags (#257). Select which UI surface(s) are
  // exposed; at least one must be on (validated server-side too).
  studioMode: {
    description: 'Legacy Studio surface (OCR debug, original 0.5.x UI)',
    isEnabled: (ctx) => ctx.studioModeEnabled,
  },
  ragPipeline: {
    description: 'New doc-centric RAG ingestion + visualization pipeline',
    isEnabled: (ctx) => ctx.ragPipelineEnabled,
  },
  // 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257). Each gates a
  // mode inside the doc workspace and triggers a router-level redirect
  // when a disabled mode is requested via deep link. Effective only when
  // ragPipeline is enabled.
  inspectMode: {
    description: 'Doc workspace Inspect mode (tree + bbox debug view)',
    isEnabled: (ctx) => ctx.ragPipelineEnabled && ctx.inspectModeEnabled,
  },
  linkedMode: {
    description: 'Doc workspace Linked mode (preview + aligned chunks panel)',
    isEnabled: (ctx) => ctx.ragPipelineEnabled && ctx.linkedModeEnabled,
  },
  analysisEditor: {
    description: 'Editing converted analysis results',
    isEnabled: (ctx) => ctx.analysisEditorEnabled,
  },
  sampleDocument: {
    description: 'The sample document offered while the library is empty',
    isEnabled: (ctx) => ctx.sampleDocumentEnabled,
  },
}

export const useFeatureFlagStore = defineStore('feature-flags', () => {
  const engine = ref<ConversionEngine | null>(null)
  const deploymentMode = ref<DeploymentMode | null>(null)
  const maxPageCount = ref<number>(0)
  const maxFileSizeMb = ref<number>(0)
  const ingestionAvailable = ref(false)
  const askVisible = ref(false)
  // What Ask can do (#462). Off until health says otherwise.
  const askLevel = ref<AskAvailability>('off')
  // Who the answers are written by, when it is outside the machine (#464).
  const askRemote = ref<string | null>(null)
  // Chat (#483) is hidden until health says it shows, and off until it says it runs.
  const chatVisible = ref(false)
  const chatLevel = ref<AskAvailability>('off')
  // Settings need the admin token to change (#466).
  const settingsProtected = ref(false)
  // 0.6.1 — Surface master flags (#257). Defaults match production target:
  // legacy Studio off, new RAG pipeline on.
  const studioModeEnabled = ref(false)
  const ragPipelineEnabled = ref(true)
  // 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257). Default true
  // so a backend without these fields behaves like the legacy one.
  const inspectModeEnabled = ref(true)
  const linkedModeEnabled = ref(true)
  // Fail closed when health is unavailable or comes from an older backend
  // that does not advertise the editor API.
  const analysisEditorEnabled = ref(false)
  // Off until the backend says it ships a sample (#458): an older one has none.
  const sampleDocumentEnabled = ref(false)
  const appVersion = ref<string>(__APP_VERSION__)
  const loaded = ref(false)
  const error = ref<string | null>(null)

  const context = computed<FeatureFlagContext>(() => ({
    engine: engine.value,
    deploymentMode: deploymentMode.value,
    ingestionAvailable: ingestionAvailable.value,
    askVisible: askVisible.value,
    askLevel: askLevel.value,
    chatVisible: chatVisible.value,
    chatLevel: chatLevel.value,
    studioModeEnabled: studioModeEnabled.value,
    ragPipelineEnabled: ragPipelineEnabled.value,
    inspectModeEnabled: inspectModeEnabled.value,
    linkedModeEnabled: linkedModeEnabled.value,
    analysisEditorEnabled: analysisEditorEnabled.value,
    sampleDocumentEnabled: sampleDocumentEnabled.value,
  }))

  function isEnabled(flag: FeatureFlag): boolean {
    if (!loaded.value) return false
    const def = featureRegistry[flag]
    return def.isEnabled(context.value)
  }

  // Single in-flight promise so concurrent callers (main.ts boot kick-off
  // + the router beforeEach guard's await) share one HTTP request instead
  // of racing duplicate `/api/health` calls. Cleared on settle so a future
  // explicit reload can re-fetch.
  let loadPromise: Promise<void> | null = null

  function applyHealth(data: HealthResponse): void {
    engine.value = data.engine
    deploymentMode.value = data.deploymentMode ?? 'self-hosted'
    maxPageCount.value = data.maxPageCount ?? 0
    maxFileSizeMb.value = data.maxFileSizeMb ?? 0
    ingestionAvailable.value = data.ingestionAvailable ?? false
    askVisible.value = (data.askMode ?? 'visible') === 'visible'
    askLevel.value = data.askLevel ?? 'off'
    askRemote.value = data.askRemote ?? null
    chatVisible.value = data.chatMode === 'visible'
    chatLevel.value = data.chatLevel ?? 'off'
    settingsProtected.value = data.settingsProtected ?? false
    // 0.6.1 — surface flags. Backward compat: missing studio → false
    // (production target), missing rag pipeline → true (legacy behaviour).
    studioModeEnabled.value = data.studioModeEnabled ?? false
    ragPipelineEnabled.value = data.ragPipelineEnabled ?? true
    // Sub-flags: fall back to true so an older backend keeps every mode
    // visible.
    inspectModeEnabled.value = data.inspectModeEnabled ?? true
    linkedModeEnabled.value = data.linkedModeEnabled ?? true
    analysisEditorEnabled.value = data.analysisEditorEnabled ?? false
    sampleDocumentEnabled.value = data.sampleDocumentEnabled ?? false
    appMaxFileSizeMb.value = maxFileSizeMb.value
    appMaxPageCount.value = maxPageCount.value
    if (data.version) appVersion.value = data.version
  }

  function load(): Promise<void> {
    if (loaded.value) return Promise.resolve()
    if (loadPromise) return loadPromise
    loadPromise = (async () => {
      try {
        const data = await fetchHealth()
        applyHealth(data)
        loaded.value = true
        error.value = null
      } catch (e) {
        error.value = e instanceof Error ? e.message : 'Failed to load feature flags'
        loaded.value = true
      } finally {
        loadPromise = null
      }
    })()
    return loadPromise
  }

  /**
   * Force a fresh `/api/health` fetch (#317). Called after a runtime-config
   * write so `askLevel` (and every surface gated on it) follows
   * without a page reload. Awaits any in-flight load first so the re-fetch
   * cannot resolve against a stale response.
   */
  async function reload(): Promise<void> {
    if (loadPromise) await loadPromise
    loaded.value = false
    await load()
  }

  /**
   * Convenience accessor for `resolveMode` — returns the three doc
   * workspace mode flags as a `Record<DocMode, boolean>` so the routing
   * guard does not need to know about the FeatureFlag union.
   */
  /**
   * Workspace mode-flag map consumed by `resolveMode` (#210 / #263 / #264 / #225).
   *
   * `inspect_mode_enabled` gates Parse.
   *
   * `ingestionAvailable` from `/api/health` is still exposed via the
   * `ingestion` registry entry below — components that drive the
   * actual push action consult that flag, not `getModeFlags()`.
   */
  function getModeFlags(): { parse: boolean } {
    return {
      parse: inspectModeEnabled.value,
    }
  }

  return {
    engine,
    deploymentMode,
    maxPageCount,
    maxFileSizeMb,
    ingestionAvailable,
    askVisible,
    askLevel,
    askRemote,
    chatVisible,
    chatLevel,
    settingsProtected,
    studioModeEnabled,
    ragPipelineEnabled,
    inspectModeEnabled,
    linkedModeEnabled,
    analysisEditorEnabled,
    sampleDocumentEnabled,
    appVersion,
    loaded,
    error,
    isEnabled,
    getModeFlags,
    load,
    reload,
  }
})
