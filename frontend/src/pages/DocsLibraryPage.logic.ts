/**
 * Pure helpers for the selection & analysis actions of the docs library (#354).
 *
 * Extracted from `DocsLibraryPage.vue` to be unit-tested without a DOM;
 * analysis-grouping/action resolution lives in `features/analysis/library.ts`
 * so both the separated (0.7.3) and integrated (0.7.4) UI layouts share it.
 */

export {
  groupAnalysesByDocument,
  resolveDocumentAnalysisAction,
} from '../features/analysis/library'
export type { DocumentAnalysisAction } from '../features/analysis/library'

export type SelectionState = 'none' | 'some' | 'all'

/** How much of the listed documents the selection covers. */
export function getSelectionState(
  selected: ReadonlySet<string>,
  listed: readonly string[],
): SelectionState {
  const count = listed.filter((id) => selected.has(id)).length
  if (count === 0) return 'none'
  return count === listed.length ? 'all' : 'some'
}

/** Select every listed document, or none once they all are. */
export function toggleListed(
  selected: ReadonlySet<string>,
  listed: readonly string[],
): Set<string> {
  return getSelectionState(selected, listed) === 'all' ? new Set() : new Set(listed)
}

export function toggleOne(selected: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(selected)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  return next
}

/** Drop what the filter or a deletion took off the list. */
export function keepListed(selected: ReadonlySet<string>, listed: readonly string[]): Set<string> {
  return new Set(listed.filter((id) => selected.has(id)))
}
