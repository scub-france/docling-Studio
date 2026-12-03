import type { FlagAdminEntry, FlagCategoryId } from './types'

export interface FlagCategoryGroup {
  id: FlagCategoryId
  titleKey: string
  flags: FlagAdminEntry[]
}

const CATEGORY_ORDER: readonly FlagCategoryId[] = [
  'surfaces',
  'pipeline',
  'askMcp',
  'integrations',
  'quotas',
]

const CATEGORY_TITLE_KEYS: Record<FlagCategoryId, string> = {
  surfaces: 'flagAdmin.cat.surfaces',
  pipeline: 'flagAdmin.cat.pipeline',
  askMcp: 'flagAdmin.cat.askMcp',
  integrations: 'flagAdmin.cat.integrations',
  quotas: 'flagAdmin.cat.quotas',
}

const FLAG_CATEGORY_MAP: Record<string, FlagCategoryId> = {
  'studio.mode': 'surfaces',
  'rag.pipeline': 'surfaces',
  'rag.inspect': 'surfaces',
  'rag.linked': 'surfaces',
  'analysis.editor': 'surfaces',
  'ui.disclaimer_banner': 'surfaces',
  'ui.unified_docs_view': 'surfaces',
  'chunking.enabled': 'pipeline',
  'ingestion.enabled': 'pipeline',
  'graph.view': 'pipeline',
  'analyses.json_import': 'pipeline',
  'documents.paste_image': 'pipeline',
  'ask.surface': 'askMcp',
  'ask.reasoning': 'askMcp',
  'ask.max_iterations': 'askMcp',
  'mcp.server': 'askMcp',
  'mcp.apps': 'askMcp',
  'mcp.citation_card': 'askMcp',
  'admin.config_write': 'integrations',
  'integrations.google_drive': 'integrations',
  'limits.max_file_size_mb': 'quotas',
  'limits.max_page_count': 'quotas',
  'limits.max_paste_image_mb': 'quotas',
  'limits.rate_limit_rpm': 'quotas',
  'conversion.default_table_mode': 'quotas',
  'conversion.batch_page_size': 'quotas',
}

const FLAG_UNIT_MAP: Record<string, string> = {
  'limits.max_file_size_mb': 'MB',
  'limits.max_page_count': 'pages',
  'limits.max_paste_image_mb': 'MB',
  'limits.rate_limit_rpm': 'req/min',
  'conversion.batch_page_size': 'pages',
  'ask.max_iterations': 'iters',
}

const ZERO_MEANS_UNLIMITED_KEYS: ReadonlySet<string> = new Set([
  'limits.max_file_size_mb',
  'limits.max_page_count',
  'limits.max_paste_image_mb',
  'limits.rate_limit_rpm',
  'conversion.batch_page_size',
])

export function categorizeFlag(entry: FlagAdminEntry): FlagCategoryId {
  const mapped = FLAG_CATEGORY_MAP[entry.key]
  if (mapped) return mapped
  if (entry.valueType !== 'boolean' || entry.key.startsWith('limits.')) {
    return 'quotas'
  }
  return 'integrations'
}

export function groupFlagsByCategory(entries: readonly FlagAdminEntry[]): FlagCategoryGroup[] {
  const buckets = new Map<FlagCategoryId, FlagAdminEntry[]>()
  for (const id of CATEGORY_ORDER) {
    buckets.set(id, [])
  }
  for (const entry of entries) {
    const id = categorizeFlag(entry)
    buckets.get(id)?.push(entry)
  }

  return CATEGORY_ORDER.map((id) => ({
    id,
    titleKey: CATEGORY_TITLE_KEYS[id],
    flags: buckets.get(id) ?? [],
  })).filter((group) => group.flags.length > 0)
}

export function getFlagUnit(flagKey: string): string | null {
  return FLAG_UNIT_MAP[flagKey] ?? null
}

export function isZeroUnlimited(flagKey: string): boolean {
  return ZERO_MEANS_UNLIMITED_KEYS.has(flagKey)
}

export function isFlagBlocked(entry: FlagAdminEntry): boolean {
  return (
    entry.effectiveReason === 'PRECONDITION_FAILED' ||
    entry.effectiveReason === 'CAPABILITY_UNAVAILABLE'
  )
}
