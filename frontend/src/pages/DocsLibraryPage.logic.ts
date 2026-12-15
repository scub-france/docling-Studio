/**
 * Pure helpers for the search and the selection of the docs library (#354).
 *
 * Only listed documents stay selected, so the count and **Analyze** always
 * match the rows the user sees. Extracted from `DocsLibraryPage.vue` to be
 * unit-tested without a DOM; every selection helper returns a new set.
 */
import { matchesFilename } from '../features/document/files'
import { matchesTag } from '../features/library/tags'
import type { Document } from '../shared/types'

/** The search of the library: part of the file name, or of a tag the document carries (#485). */
export function matchesSearch(doc: Pick<Document, 'filename' | 'tags'>, query: string): boolean {
  return matchesFilename(doc, query) || matchesTag(doc.tags ?? [], query)
}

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
