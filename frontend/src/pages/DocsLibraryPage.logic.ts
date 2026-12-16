/**
 * Pure helpers for the selection of the docs library (#354).
 *
 * Only listed documents stay selected, so the count and **Analyze** always
 * match the rows the user sees. Extracted from `DocsLibraryPage.vue` to be
 * unit-tested without a DOM; every helper returns a new set.
 */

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

/**
 * When a document last changed: its import, or the latest moment of its latest
 * analysis (finished, started, or queued), whichever is later. The "Updated"
 * column showed the import date alone, so a document analysed today read as
 * untouched since its upload.
 */
export function lastActivityAt(
  importedAt: string,
  latest: { createdAt: string; startedAt: string | null; completedAt: string | null } | null,
): string {
  const moments = [importedAt, latest?.createdAt, latest?.startedAt, latest?.completedAt]
  let last = importedAt
  for (const moment of moments) {
    if (moment && Date.parse(moment) > Date.parse(last)) last = moment
  }
  return last
}
