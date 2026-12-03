import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { apiFetch } from '@/shared/api/http'
import { OPENFEATURE_FLAG_KEYS, type PrincipalView } from '@/shared/auth'
import {
  appDefaultTableMode,
  appMaxFileSizeMb,
  appMaxPageCount,
  appMaxPasteImageMb,
  type DefaultTableMode,
} from '../../shared/appConfig'
import {
  DEFAULT_IDENTITY_CONTEXT,
  evaluateOpenFeatureFlags,
  hasReadyOpenFeatureProvider,
  normalizeIdentityContext,
  readOpenFeatureSnapshot,
  updateOpenFeatureIdentity,
  type IdentityContext,
  type IdentityContextInput,
  type OpenFeatureEvaluationSnapshot,
  type OpenFeatureFlagKeyName,
  type OpenFeatureFlagResolution,
  type OpenFeatureQuotaResolutions,
  type OpenFeatureQuotaValueMap,
} from './openfeatureClient'

type ConversionEngine = 'local' | 'remote'
type DeploymentMode = 'self-hosted' | 'huggingface'

interface HealthResponse {
  status: string
  version?: string
  engine: ConversionEngine
  deploymentMode?: DeploymentMode
  maxPageCount?: number
  maxFileSizeMb?: number
  maxPasteImageSizeMb?: number
  rateLimitRpm?: number
  defaultTableMode?: DefaultTableMode
  batchPageSize?: number
  askMaxIterations?: number
  ingestionAvailable?: boolean
  reasoningAvailable?: boolean
  // ASK_MODE. Missing on an older backend, which always showed Ask: read as
  // 'visible'.
  askMode?: 'hidden' | 'visible'
  // 0.6.1 — Surface master flags (#257). Optional for backward compat:
  // studio defaults to false (production target), rag pipeline to true.
  studioModeEnabled?: boolean
  ragPipelineEnabled?: boolean
  // 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257). Optional so an
  // older backend image without these fields keeps working: missing → true.
  inspectModeEnabled?: boolean
  linkedModeEnabled?: boolean
  analysisEditorEnabled?: boolean
  chunkingEnabled?: boolean
  graphViewEnabled?: boolean
  analysisJsonImportEnabled?: boolean
  pasteImageEnabled?: boolean
  adminConfigWriteEnabled?: boolean
  disclaimerEnabled?: boolean
}

export type FeatureFlag =
  | 'chunking'
  | 'disclaimer'
  | 'ingestion'
  | 'reasoning'
  | 'ask'
  | 'studioMode'
  | 'ragPipeline'
  | 'inspectMode'
  | 'linkedMode'
  | 'analysisEditor'
  | 'graphView'
  | 'analysisJsonImport'
  | 'pasteImage'
  | 'adminConfigWrite'
  | 'mcpServer'
  | 'mcpApps'
  | 'mcpCitationCard'
  | 'googleDrive'
  | 'unifiedDocsView'

export interface FeatureFlagResolutionDetails {
  value: boolean
  reason: string
  blockedBy?: string
}

interface FeatureFlagDef {
  description: string
  isEnabled: (ctx: FeatureFlagContext) => boolean
}

interface FeatureFlagContext {
  engine: ConversionEngine | null
  deploymentMode: DeploymentMode | null
  chunkingEnabled: boolean
  disclaimerEnabled: boolean
  ofrepDisclaimerProvided: boolean
  ingestionAvailable: boolean
  ingestionEnabled: boolean
  ofrepIngestionProvided: boolean
  reasoningAvailable: boolean
  askVisible: boolean
  askReasoningEnabled: boolean
  studioModeEnabled: boolean
  ragPipelineEnabled: boolean
  inspectModeEnabled: boolean
  linkedModeEnabled: boolean
  analysisEditorEnabled: boolean
  graphViewEnabled: boolean
  analysisJsonImportEnabled: boolean
  pasteImageEnabled: boolean
  adminConfigWriteEnabled: boolean
  mcpServerEnabled: boolean
  mcpAppsEnabled: boolean
  mcpCitationCardEnabled: boolean
  googleDriveEnabled: boolean
  unifiedDocsViewEnabled: boolean
}

const DEFAULT_FALLBACK_FLAGS: Record<OpenFeatureFlagKeyName, boolean> = {
  studioMode: false,
  ragPipeline: true,
  inspectMode: true,
  linkedMode: true,
  analysisEditor: false,
  ask: false,
  reasoning: true,
  mcpServer: true,
  mcpApps: true,
  mcpCitationCard: false,
  chunking: true,
  ingestion: false,
  graphView: true,
  analysisJsonImport: true,
  pasteImage: true,
  adminConfigWrite: true,
  disclaimer: false,
  googleDrive: false,
  unifiedDocsView: true,
}

const DEFAULT_FALLBACK_QUOTAS: OpenFeatureQuotaValueMap = {
  maxFileSizeMb: 0,
  maxPageCount: 0,
  maxPasteImageMb: 10,
  rateLimitRpm: 100,
  defaultTableMode: 'accurate',
  batchPageSize: 0,
  askMaxIterations: 5,
}

const featureRegistry: Record<FeatureFlag, FeatureFlagDef> = {
  chunking: {
    description: 'Document chunking for RAG preparation',
    isEnabled: (ctx) => ctx.engine !== null && ctx.chunkingEnabled,
  },
  disclaimer: {
    description: 'Show shared-instance disclaimer banner',
    isEnabled: (ctx) =>
      ctx.ofrepDisclaimerProvided ? ctx.disclaimerEnabled : ctx.deploymentMode === 'huggingface',
  },
  ingestion: {
    description: 'OpenSearch ingestion pipeline (embedding + vector indexing)',
    isEnabled: (ctx) =>
      ctx.ofrepIngestionProvided ? ctx.ingestionEnabled : ctx.ingestionAvailable,
  },
  reasoning: {
    // Backend-gated: `reasoningAvailable` is true on `/api/health` only when
    // `REASONING_ENABLED=true` AND docling-agent + mellea are importable.
    // Also gated by OpenFeature `ask.surface` + `ask.reasoning`.
    description: 'Ask tab and its reasoning trace (docling-agent runner wired)',
    isEnabled: (ctx) => ctx.askVisible && ctx.askReasoningEnabled && ctx.reasoningAvailable,
  },
  ask: {
    // ASK_MODE=visible on legacy backend or `ask.surface` via OpenFeature.
    description: 'Ask shown in the UI at all (ASK_MODE, hidden by default)',
    isEnabled: (ctx) => ctx.askVisible,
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
  graphView: {
    description: 'Document extraction graph visualization',
    isEnabled: (ctx) => ctx.graphViewEnabled,
  },
  analysisJsonImport: {
    description: 'Import pre-computed DoclingDocument JSON into analyses',
    isEnabled: (ctx) => ctx.analysisJsonImportEnabled,
  },
  pasteImage: {
    description: 'Paste clipboard images as documents',
    isEnabled: (ctx) => ctx.pasteImageEnabled,
  },
  adminConfigWrite: {
    description: 'Write runtime admin configuration settings',
    isEnabled: (ctx) => ctx.adminConfigWriteEnabled,
  },
  mcpServer: {
    description: 'MCP document server endpoint',
    isEnabled: (ctx) => ctx.mcpServerEnabled,
  },
  mcpApps: {
    description: 'MCP interactive apps support',
    isEnabled: (ctx) => ctx.mcpServerEnabled && ctx.mcpAppsEnabled,
  },
  mcpCitationCard: {
    description: 'MCP citation card UI resource',
    isEnabled: (ctx) => ctx.mcpServerEnabled && ctx.mcpAppsEnabled && ctx.mcpCitationCardEnabled,
  },
  googleDrive: {
    description: 'Google Drive folder explorer and zero-copy analysis viewer',
    isEnabled: (ctx) => ctx.ragPipelineEnabled && ctx.googleDriveEnabled,
  },
  unifiedDocsView: {
    description: 'Unify Analyses inside the Document view and hide the separate Analyses tab',
    isEnabled: (ctx) => ctx.ragPipelineEnabled && ctx.unifiedDocsViewEnabled,
  },
}

function isOpenFeatureFlagName(flag: FeatureFlag): flag is OpenFeatureFlagKeyName {
  return Object.prototype.hasOwnProperty.call(OPENFEATURE_FLAG_KEYS, flag)
}

export const useFeatureFlagStore = defineStore('feature-flags', () => {
  const engine = ref<ConversionEngine | null>(null)
  const deploymentMode = ref<DeploymentMode | null>(null)
  const maxPageCount = ref<number>(0)
  const maxFileSizeMb = ref<number>(0)
  const maxPasteImageMb = ref<number>(10)
  const rateLimitRpm = ref<number>(100)
  const defaultTableMode = ref<DefaultTableMode>('accurate')
  const batchPageSize = ref<number>(0)
  const askMaxIterations = ref<number>(5)
  const chunkingEnabled = ref(true)
  const disclaimerEnabled = ref(false)
  const ingestionAvailable = ref(false)
  const ingestionEnabled = ref(false)
  const reasoningAvailable = ref(false)
  const askVisible = ref(false)
  const askReasoningEnabled = ref(true)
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
  const graphViewEnabled = ref(true)
  const analysisJsonImportEnabled = ref(true)
  const pasteImageEnabled = ref(true)
  const adminConfigWriteEnabled = ref(true)
  const mcpServerEnabled = ref(true)
  const mcpAppsEnabled = ref(true)
  const mcpCitationCardEnabled = ref(false)
  const googleDriveEnabled = ref(false)
  const unifiedDocsViewEnabled = ref(true)
  const appVersion = ref<string>(__APP_VERSION__)
  const loaded = ref(false)
  const error = ref<string | null>(null)

  const identityContext = ref<IdentityContext>({
    orgId: DEFAULT_IDENTITY_CONTEXT.orgId,
    userId: DEFAULT_IDENTITY_CONTEXT.userId,
    roles: [...DEFAULT_IDENTITY_CONTEXT.roles],
  })

  const ofrepActive = ref(false)
  const ofrepResolutions = ref<Partial<Record<OpenFeatureFlagKeyName, OpenFeatureFlagResolution>>>(
    {},
  )
  const ofrepQuotaResolutions = ref<Partial<OpenFeatureQuotaResolutions>>({})
  let healthLoaded = false
  let lastHealthFallbacks: Record<OpenFeatureFlagKeyName, boolean> = {
    ...DEFAULT_FALLBACK_FLAGS,
  }
  let lastHealthQuotas: OpenFeatureQuotaValueMap = {
    ...DEFAULT_FALLBACK_QUOTAS,
  }

  const context = computed<FeatureFlagContext>(() => ({
    engine: engine.value,
    deploymentMode: deploymentMode.value,
    chunkingEnabled: chunkingEnabled.value,
    disclaimerEnabled: disclaimerEnabled.value,
    ofrepDisclaimerProvided:
      ofrepActive.value && Boolean(ofrepResolutions.value.disclaimer?.inPayload),
    ingestionAvailable: ingestionAvailable.value,
    ingestionEnabled: ingestionEnabled.value,
    ofrepIngestionProvided:
      ofrepActive.value && Boolean(ofrepResolutions.value.ingestion?.inPayload),
    reasoningAvailable: reasoningAvailable.value,
    askVisible: askVisible.value,
    askReasoningEnabled: askReasoningEnabled.value,
    studioModeEnabled: studioModeEnabled.value,
    ragPipelineEnabled: ragPipelineEnabled.value,
    inspectModeEnabled: inspectModeEnabled.value,
    linkedModeEnabled: linkedModeEnabled.value,
    analysisEditorEnabled: analysisEditorEnabled.value,
    graphViewEnabled: graphViewEnabled.value,
    analysisJsonImportEnabled: analysisJsonImportEnabled.value,
    pasteImageEnabled: pasteImageEnabled.value,
    adminConfigWriteEnabled: adminConfigWriteEnabled.value,
    mcpServerEnabled: mcpServerEnabled.value,
    mcpAppsEnabled: mcpAppsEnabled.value,
    mcpCitationCardEnabled: mcpCitationCardEnabled.value,
    googleDriveEnabled: googleDriveEnabled.value,
    unifiedDocsViewEnabled: unifiedDocsViewEnabled.value,
  }))

  function isEnabled(flag: FeatureFlag): boolean {
    if (!loaded.value) return false
    const def = featureRegistry[flag]
    return def.isEnabled(context.value)
  }

  function getResolutionDetails(flag: FeatureFlag): FeatureFlagResolutionDetails {
    if (!loaded.value) {
      return { value: false, reason: 'DEFAULT' }
    }

    const enabled = isEnabled(flag)
    const ofrepResolution =
      ofrepActive.value && isOpenFeatureFlagName(flag) ? ofrepResolutions.value[flag] : undefined

    if (flag === 'chunking') {
      if (ofrepResolution && ofrepResolution.inPayload) {
        if (engine.value === null && ofrepResolution.value) {
          return {
            value: false,
            reason: 'CAPABILITY_UNAVAILABLE',
            blockedBy: 'capability:conversion_engine',
          }
        }
        return {
          value: enabled,
          reason: ofrepResolution.reason,
          ...(ofrepResolution.blockedBy ? { blockedBy: ofrepResolution.blockedBy } : {}),
        }
      }
      return { value: enabled, reason: ofrepActive.value ? 'DEFAULT' : 'STATIC' }
    }

    if (flag === 'disclaimer') {
      if (ofrepResolution && ofrepResolution.inPayload) {
        return {
          value: enabled,
          reason: ofrepResolution.reason,
          ...(ofrepResolution.blockedBy ? { blockedBy: ofrepResolution.blockedBy } : {}),
        }
      }
      return { value: enabled, reason: ofrepActive.value ? 'DEFAULT' : 'STATIC' }
    }

    if (flag === 'ingestion') {
      if (ofrepResolution && ofrepResolution.inPayload) {
        return {
          value: enabled,
          reason: ofrepResolution.reason,
          ...(ofrepResolution.blockedBy ? { blockedBy: ofrepResolution.blockedBy } : {}),
        }
      }
      return {
        value: enabled,
        reason: enabled ? (ofrepActive.value ? 'DEFAULT' : 'STATIC') : 'CAPABILITY_UNAVAILABLE',
      }
    }

    if (flag === 'reasoning') {
      if (ofrepResolution && ofrepResolution.inPayload && !ofrepResolution.value) {
        return {
          value: false,
          reason: ofrepResolution.reason,
          ...(ofrepResolution.blockedBy ? { blockedBy: ofrepResolution.blockedBy } : {}),
        }
      }
      if (!askVisible.value) {
        return {
          value: false,
          reason: ofrepActive.value ? 'PRECONDITION_FAILED' : 'FALLBACK',
          blockedBy: OPENFEATURE_FLAG_KEYS.ask,
        }
      }
      if (!reasoningAvailable.value) {
        return {
          value: false,
          reason: 'CAPABILITY_UNAVAILABLE',
          blockedBy: 'capability:reasoning_runner',
        }
      }
      if (!askReasoningEnabled.value) {
        return {
          value: false,
          reason: ofrepResolution?.reason ?? 'DISABLED',
          ...(ofrepResolution?.blockedBy ? { blockedBy: ofrepResolution.blockedBy } : {}),
        }
      }
      return {
        value: true,
        reason: ofrepResolution?.inPayload
          ? ofrepResolution.reason
          : ofrepActive.value
            ? 'DEFAULT'
            : 'FALLBACK',
      }
    }

    if (ofrepResolution && ofrepResolution.inPayload) {
      if (!enabled && ofrepResolution.value) {
        if ((flag === 'inspectMode' || flag === 'linkedMode') && !ragPipelineEnabled.value) {
          return {
            value: false,
            reason: 'PRECONDITION_FAILED',
            blockedBy: OPENFEATURE_FLAG_KEYS.ragPipeline,
          }
        }
      }
      return {
        value: enabled,
        reason: ofrepResolution.reason,
        ...(ofrepResolution.blockedBy ? { blockedBy: ofrepResolution.blockedBy } : {}),
      }
    }

    if (!enabled) {
      if ((flag === 'inspectMode' || flag === 'linkedMode') && !ragPipelineEnabled.value) {
        return {
          value: false,
          reason: ofrepActive.value ? 'PRECONDITION_FAILED' : 'FALLBACK',
          blockedBy: OPENFEATURE_FLAG_KEYS.ragPipeline,
        }
      }
    }

    return {
      value: enabled,
      reason: ofrepActive.value ? 'DEFAULT' : 'FALLBACK',
    }
  }

  // Single in-flight promise so concurrent callers (main.ts boot kick-off
  // + the router beforeEach guard's await) share one HTTP request instead
  // of racing duplicate `/api/health` calls. Cleared on settle so a future
  // explicit reload can re-fetch.
  let loadPromise: Promise<void> | null = null

  function syncSharedAppConfig(): void {
    appMaxFileSizeMb.value = maxFileSizeMb.value
    appMaxPageCount.value = maxPageCount.value
    appMaxPasteImageMb.value = maxPasteImageMb.value
    appDefaultTableMode.value = defaultTableMode.value
  }

  function extractHealthFallbacks(data: HealthResponse): Record<OpenFeatureFlagKeyName, boolean> {
    return {
      studioMode: data.studioModeEnabled ?? false,
      ragPipeline: data.ragPipelineEnabled ?? true,
      inspectMode: data.inspectModeEnabled ?? true,
      linkedMode: data.linkedModeEnabled ?? true,
      analysisEditor: data.analysisEditorEnabled ?? false,
      ask: (data.askMode ?? 'visible') === 'visible',
      reasoning: true,
      mcpServer: true,
      mcpApps: true,
      mcpCitationCard: false,
      chunking: data.chunkingEnabled ?? true,
      ingestion: data.ingestionAvailable ?? false,
      graphView: data.graphViewEnabled ?? true,
      analysisJsonImport: data.analysisJsonImportEnabled ?? true,
      pasteImage: data.pasteImageEnabled ?? true,
      adminConfigWrite: data.adminConfigWriteEnabled ?? true,
      disclaimer:
        data.disclaimerEnabled ?? (data.deploymentMode ?? 'self-hosted') === 'huggingface',
      googleDrive: false,
      unifiedDocsView: true,
    }
  }

  function extractHealthQuotas(data: HealthResponse): OpenFeatureQuotaValueMap {
    return {
      maxFileSizeMb: data.maxFileSizeMb ?? 0,
      maxPageCount: data.maxPageCount ?? 0,
      maxPasteImageMb: data.maxPasteImageSizeMb ?? 10,
      rateLimitRpm: data.rateLimitRpm ?? 100,
      defaultTableMode: data.defaultTableMode === 'fast' ? 'fast' : 'accurate',
      batchPageSize: data.batchPageSize ?? 0,
      askMaxIterations: data.askMaxIterations ?? 5,
    }
  }

  function applyHealthCapabilities(data: HealthResponse): void {
    engine.value = data.engine
    deploymentMode.value = data.deploymentMode ?? 'self-hosted'
    maxPageCount.value = data.maxPageCount ?? 0
    maxFileSizeMb.value = data.maxFileSizeMb ?? 0
    maxPasteImageMb.value = data.maxPasteImageSizeMb ?? 10
    rateLimitRpm.value = data.rateLimitRpm ?? 100
    defaultTableMode.value = data.defaultTableMode === 'fast' ? 'fast' : 'accurate'
    batchPageSize.value = data.batchPageSize ?? 0
    askMaxIterations.value = data.askMaxIterations ?? 5
    ingestionAvailable.value = data.ingestionAvailable ?? false
    reasoningAvailable.value = data.reasoningAvailable ?? false
    syncSharedAppConfig()
    if (data.version) appVersion.value = data.version
  }

  function applyFallbackFlags(
    fallbacks: Record<OpenFeatureFlagKeyName, boolean>,
    quotas: OpenFeatureQuotaValueMap,
  ): void {
    ofrepActive.value = false
    ofrepResolutions.value = {}
    ofrepQuotaResolutions.value = {}
    studioModeEnabled.value = fallbacks.studioMode
    ragPipelineEnabled.value = fallbacks.ragPipeline
    inspectModeEnabled.value = fallbacks.inspectMode
    linkedModeEnabled.value = fallbacks.linkedMode
    analysisEditorEnabled.value = fallbacks.analysisEditor
    askVisible.value = fallbacks.ask
    askReasoningEnabled.value = fallbacks.reasoning
    mcpServerEnabled.value = fallbacks.mcpServer
    mcpAppsEnabled.value = fallbacks.mcpApps
    mcpCitationCardEnabled.value = fallbacks.mcpCitationCard
    chunkingEnabled.value = fallbacks.chunking
    ingestionEnabled.value = fallbacks.ingestion
    disclaimerEnabled.value = fallbacks.disclaimer
    graphViewEnabled.value = fallbacks.graphView
    analysisJsonImportEnabled.value = fallbacks.analysisJsonImport
    pasteImageEnabled.value = fallbacks.pasteImage
    adminConfigWriteEnabled.value = fallbacks.adminConfigWrite
    googleDriveEnabled.value = fallbacks.googleDrive
    unifiedDocsViewEnabled.value = fallbacks.unifiedDocsView

    maxFileSizeMb.value = quotas.maxFileSizeMb
    maxPageCount.value = quotas.maxPageCount
    maxPasteImageMb.value = quotas.maxPasteImageMb
    rateLimitRpm.value = quotas.rateLimitRpm
    defaultTableMode.value = quotas.defaultTableMode
    batchPageSize.value = quotas.batchPageSize
    askMaxIterations.value = quotas.askMaxIterations
    syncSharedAppConfig()
  }

  function applyOpenFeatureSnapshot(
    snapshot: Extract<OpenFeatureEvaluationSnapshot, { available: true }>,
  ): void {
    ofrepActive.value = true
    ofrepResolutions.value = snapshot.flags
    ofrepQuotaResolutions.value = snapshot.quotas
    studioModeEnabled.value = snapshot.flags.studioMode.value
    ragPipelineEnabled.value = snapshot.flags.ragPipeline.value
    inspectModeEnabled.value = snapshot.flags.inspectMode.value
    linkedModeEnabled.value = snapshot.flags.linkedMode.value
    analysisEditorEnabled.value = snapshot.flags.analysisEditor.value
    askVisible.value = snapshot.flags.ask.value
    askReasoningEnabled.value = snapshot.flags.reasoning.value
    mcpServerEnabled.value = snapshot.flags.mcpServer.value
    mcpAppsEnabled.value = snapshot.flags.mcpApps.value
    mcpCitationCardEnabled.value = snapshot.flags.mcpCitationCard.value
    chunkingEnabled.value = snapshot.flags.chunking.value
    ingestionEnabled.value = snapshot.flags.ingestion.value
    disclaimerEnabled.value = snapshot.flags.disclaimer.value
    graphViewEnabled.value = snapshot.flags.graphView.value
    analysisJsonImportEnabled.value = snapshot.flags.analysisJsonImport.value
    pasteImageEnabled.value = snapshot.flags.pasteImage.value
    adminConfigWriteEnabled.value = snapshot.flags.adminConfigWrite.value
    googleDriveEnabled.value = snapshot.flags.googleDrive.value
    unifiedDocsViewEnabled.value = snapshot.flags.unifiedDocsView.value

    maxFileSizeMb.value = snapshot.quotas.maxFileSizeMb.value
    maxPageCount.value = snapshot.quotas.maxPageCount.value
    maxPasteImageMb.value = snapshot.quotas.maxPasteImageMb.value
    rateLimitRpm.value = snapshot.quotas.rateLimitRpm.value
    defaultTableMode.value = snapshot.quotas.defaultTableMode.value
    batchPageSize.value = snapshot.quotas.batchPageSize.value
    askMaxIterations.value = snapshot.quotas.askMaxIterations.value
    syncSharedAppConfig()
  }

  function load(): Promise<void> {
    if (loaded.value && healthLoaded) return Promise.resolve()
    if (loadPromise) return loadPromise
    loadPromise = (async () => {
      try {
        const data = await apiFetch<HealthResponse>('/api/health')
        applyHealthCapabilities(data)
        const fallbacks = extractHealthFallbacks(data)
        const quotas = extractHealthQuotas(data)
        lastHealthFallbacks = fallbacks
        lastHealthQuotas = quotas

        const snapshot = await evaluateOpenFeatureFlags({
          refresh: true,
          fallbackDefaults: fallbacks,
          fallbackQuotas: quotas,
        })

        if (snapshot.available) {
          applyOpenFeatureSnapshot(snapshot)
        } else {
          applyFallbackFlags(fallbacks, quotas)
        }

        healthLoaded = true
        loaded.value = true
        error.value = null
      } catch (e) {
        error.value = e instanceof Error ? e.message : 'Failed to load feature flags'
        healthLoaded = true
        loaded.value = true
      } finally {
        loadPromise = null
      }
    })()
    return loadPromise
  }

  /**
   * Force a fresh `/api/health` + OpenFeature OFREP fetch (#317). Called after
   * a runtime-config write so `reasoningAvailable` and server-resolved flags
   * follow without a page reload. Awaits any in-flight load first so the
   * re-fetch cannot resolve against a stale response.
   */
  async function reload(): Promise<void> {
    if (loadPromise) await loadPromise
    loaded.value = false
    healthLoaded = false
    await load()
  }

  /**
   * Updates the active tenant/user evaluation context (`targetingKey: org:<orgId>`,
   * `org_id`, `user_id`, `roles`) and refreshes OpenFeature flag evaluations.
   */
  async function setIdentityContext(
    principal: Pick<PrincipalView, 'orgId' | 'userId' | 'roles'> | null,
  ): Promise<void> {
    if (loadPromise) {
      await loadPromise
    }

    identityContext.value = normalizeIdentityContext(principal as IdentityContextInput | null)
    const hadReadyProvider = hasReadyOpenFeatureProvider()
    await updateOpenFeatureIdentity(principal)

    const snapshot = hadReadyProvider
      ? readOpenFeatureSnapshot(lastHealthFallbacks, lastHealthQuotas)
      : await evaluateOpenFeatureFlags({
          refresh: true,
          fallbackDefaults: lastHealthFallbacks,
          fallbackQuotas: lastHealthQuotas,
        })

    if (snapshot.available) {
      applyOpenFeatureSnapshot(snapshot)
      loaded.value = true
    } else if (healthLoaded) {
      applyFallbackFlags(lastHealthFallbacks, lastHealthQuotas)
    }
  }

  /**
   * Workspace mode-flag map consumed by `resolveMode` (#210 / #263 / #264 / #225).
   *
   * `inspect_mode_enabled` (`rag.inspect`) gates Parse.
   *
   * `ingestionAvailable` from `/api/health` is still exposed via the
   * `ingestion` registry entry — components that drive the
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
    maxPasteImageMb,
    rateLimitRpm,
    defaultTableMode,
    batchPageSize,
    askMaxIterations,
    chunkingEnabled,
    disclaimerEnabled,
    ingestionAvailable,
    ingestionEnabled,
    reasoningAvailable,
    askVisible,
    studioModeEnabled,
    ragPipelineEnabled,
    inspectModeEnabled,
    linkedModeEnabled,
    analysisEditorEnabled,
    graphViewEnabled,
    analysisJsonImportEnabled,
    pasteImageEnabled,
    adminConfigWriteEnabled,
    mcpServerEnabled,
    mcpAppsEnabled,
    mcpCitationCardEnabled,
    googleDriveEnabled,
    unifiedDocsViewEnabled,
    appVersion,
    loaded,
    error,
    identityContext,
    isEnabled,
    getResolutionDetails,
    getModeFlags,
    setIdentityContext,
    load,
    reload,
  }
})
