import { OFREPWebProvider } from '@openfeature/ofrep-web-provider'
import {
  OpenFeature,
  ProviderEvents,
  type EvaluationContext,
  type Logger,
} from '@openfeature/web-sdk'
import {
  OPENFEATURE_FLAG_KEYS,
  resolveAccessToken,
  type OpenFeatureFlagKey,
  type PrincipalView,
} from '@/shared/auth'

export type IdentityContextInput = Pick<PrincipalView, 'orgId' | 'userId' | 'roles'>

export interface IdentityContext {
  orgId: string
  userId: string
  roles: string[]
}

export const DEFAULT_IDENTITY_CONTEXT: IdentityContext = {
  orgId: 'default',
  userId: 'system',
  roles: [],
}

export type OpenFeatureFlagKeyName = keyof typeof OPENFEATURE_FLAG_KEYS

export interface OpenFeatureFlagResolution {
  key: OpenFeatureFlagKey
  value: boolean
  reason: string
  variant?: string
  blockedBy?: string
  inPayload: boolean
}

export type OpenFeatureEvaluationSnapshot =
  | {
      available: true
      flags: Record<OpenFeatureFlagKeyName, OpenFeatureFlagResolution>
    }
  | {
      available: false
    }

const CATALOG_DEFAULT_VALUES: Record<OpenFeatureFlagKeyName, boolean> = {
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
}

const silentLogger: Logger = {
  error: () => {},
  warn: () => {},
  info: () => {},
  debug: () => {},
}

let loggerConfigured = false
let activeProvider: OFREPWebProvider | null = null
let lastFetchSucceeded = false

function ensureQuietOpenFeatureLogger(): void {
  if (!loggerConfigured) {
    OpenFeature.setLogger(silentLogger)
    loggerConfigured = true
  }
}

export function resolveOfrepBaseUrl(): string {
  if (
    typeof window !== 'undefined' &&
    window.location?.origin &&
    window.location.origin !== 'null'
  ) {
    return `${window.location.origin}/api`
  }
  return 'http://localhost:3000/api'
}

export function normalizeIdentityContext(identity: IdentityContextInput | null): IdentityContext {
  if (!identity) {
    return {
      orgId: DEFAULT_IDENTITY_CONTEXT.orgId,
      userId: DEFAULT_IDENTITY_CONTEXT.userId,
      roles: [...DEFAULT_IDENTITY_CONTEXT.roles],
    }
  }
  return {
    orgId: identity.orgId,
    userId: identity.userId,
    roles: [...identity.roles],
  }
}

export function toEvaluationContext(identity: IdentityContextInput | null): EvaluationContext {
  const normalized = normalizeIdentityContext(identity)
  return {
    targetingKey: `org:${normalized.orgId}`,
    org_id: normalized.orgId,
    user_id: normalized.userId,
    roles: normalized.roles,
  }
}

function canonicalizeHeaderName(name: string): string {
  const lower = name.toLowerCase()
  if (lower === 'authorization') return 'Authorization'
  if (lower === 'content-type') return 'Content-Type'
  if (lower === 'if-none-match') return 'If-None-Match'
  return name
}

const ofrepFetch: typeof fetch = async (input, init) => {
  lastFetchSucceeded = false
  const request = input instanceof Request ? input : new Request(input, init)
  const parsedUrl = new URL(request.url)
  const relativeUrl = `${parsedUrl.pathname}${parsedUrl.search}`

  const headers: Record<string, string> = {}
  request.headers.forEach((value, key) => {
    headers[canonicalizeHeaderName(key)] = value
  })

  const body =
    request.method !== 'GET' && request.method !== 'HEAD' ? await request.text() : undefined

  const response = await globalThis.fetch(relativeUrl, {
    method: request.method,
    headers,
    ...(body !== undefined ? { body } : {}),
    ...(init?.signal ? { signal: init.signal } : {}),
  })

  if (!response.headers) {
    const normalizedHeaders = new Headers(
      response.ok ? { 'Content-Type': 'application/json' } : undefined,
    )
    const normalized = {
      ...response,
      headers: normalizedHeaders,
    } as Response
    if (normalized.status === 200 || normalized.status === 304) {
      lastFetchSucceeded = true
    }
    return normalized
  }

  if (response.status === 200 || response.status === 304) {
    lastFetchSucceeded = true
  }
  return response
}

function createOfrepProvider(): OFREPWebProvider {
  const provider = new OFREPWebProvider(
    {
      baseUrl: resolveOfrepBaseUrl(),
      pollInterval: -1,
      cacheMode: 'disabled',
      changeDetection: 'none',
      disableVisibilityRefresh: true,
      headersFactory: async (): Promise<[string, string][]> => {
        const token = await resolveAccessToken()
        return token ? [['Authorization', `Bearer ${token}`]] : []
      },
      fetchImplementation: ofrepFetch,
    },
    silentLogger,
  )
  provider.events.addHandler(ProviderEvents.Error, () => {
    lastFetchSucceeded = false
  })
  return provider
}

async function teardownProvider(): Promise<void> {
  activeProvider = null
  lastFetchSucceeded = false
  await OpenFeature.clearProviders()
}

export function hasReadyOpenFeatureProvider(): boolean {
  return activeProvider !== null && lastFetchSucceeded
}

export function readOpenFeatureSnapshot(
  fallbackDefaults: Partial<Record<OpenFeatureFlagKeyName, boolean>> = {},
): OpenFeatureEvaluationSnapshot {
  if (!activeProvider || !lastFetchSucceeded) {
    return { available: false }
  }

  const client = OpenFeature.getClient()
  const rawCache = activeProvider.flagCache
  const flags = {} as Record<OpenFeatureFlagKeyName, OpenFeatureFlagResolution>

  const entries = Object.entries(OPENFEATURE_FLAG_KEYS) as Array<
    [OpenFeatureFlagKeyName, OpenFeatureFlagKey]
  >

  for (const [flagName, flagKey] of entries) {
    const defaultValue = fallbackDefaults[flagName] ?? CATALOG_DEFAULT_VALUES[flagName]
    const inPayload = Object.prototype.hasOwnProperty.call(rawCache, flagKey)
    const details = client.getBooleanDetails(flagKey, defaultValue)

    const rawBlockedBy = details.flagMetadata?.blockedBy ?? details.flagMetadata?.blocked_by
    const blockedBy =
      typeof rawBlockedBy === 'string' && rawBlockedBy.length > 0 ? rawBlockedBy : undefined

    const reason = inPayload ? (details.reason ?? 'STATIC') : 'DEFAULT'

    flags[flagName] = {
      key: flagKey,
      value: details.value,
      reason,
      ...(details.variant ? { variant: details.variant } : {}),
      ...(blockedBy ? { blockedBy } : {}),
      inPayload,
    }
  }

  return {
    available: true,
    flags,
  }
}

export async function evaluateOpenFeatureFlags(options?: {
  refresh?: boolean
  fallbackDefaults?: Partial<Record<OpenFeatureFlagKeyName, boolean>>
}): Promise<OpenFeatureEvaluationSnapshot> {
  ensureQuietOpenFeatureLogger()
  const shouldRefresh = options?.refresh ?? true

  if (!shouldRefresh && activeProvider && lastFetchSucceeded) {
    return readOpenFeatureSnapshot(options?.fallbackDefaults)
  }

  const existingContext = OpenFeature.getContext()
  const initialContext =
    existingContext && Object.keys(existingContext).length > 0
      ? existingContext
      : toEvaluationContext(null)

  const provider = createOfrepProvider()
  activeProvider = provider
  lastFetchSucceeded = false

  try {
    await OpenFeature.setProviderAndWait(provider, initialContext)
    if (!lastFetchSucceeded) {
      await teardownProvider()
      return { available: false }
    }
    return readOpenFeatureSnapshot(options?.fallbackDefaults)
  } catch {
    await teardownProvider()
    return { available: false }
  }
}

export async function updateOpenFeatureIdentity(
  identity: IdentityContextInput | null,
): Promise<EvaluationContext> {
  ensureQuietOpenFeatureLogger()
  const context = toEvaluationContext(identity)

  if (activeProvider && !lastFetchSucceeded) {
    await teardownProvider()
  }

  await OpenFeature.setContext(context)

  if (activeProvider && !lastFetchSucceeded) {
    await teardownProvider()
  }

  return context
}

export async function resetOpenFeatureClient(): Promise<void> {
  ensureQuietOpenFeatureLogger()
  await teardownProvider()
  await OpenFeature.clearContexts()
}
