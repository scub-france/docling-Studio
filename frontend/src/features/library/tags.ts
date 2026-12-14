/**
 * Tags on documents (#485), as the documents list shows and searches them.
 *
 * Which labels are one tag is the server's rule: here text is only folded to
 * search, so a tag is found whatever the case and accents typed.
 */

/** A tag documents carry, and how many do. */
export interface TagCount {
  key: string
  label: string
  count: number
}

/** A row of the tag popover: a tag to put on the selection. */
export interface TagOption {
  label: string
  /** Documents that carry it; null for a tag that does not exist yet. */
  count: number | null
}

/** The longest label the server takes. */
export const TAG_MAX_LENGTH = 40

/** How many chips a row shows before it counts the rest. */
export const MAX_CHIPS = 3

function fold(text: string): string {
  return text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().trim().replace(/\s+/g, ' ')
}

/** The search of the documents list: part of a tag label, whatever the case and accents. */
export function matchesTag(labels: readonly string[], query: string): boolean {
  const q = fold(query)
  return !q || labels.some((label) => fold(label).includes(q))
}

/**
 * What the popover offers for the text typed: the tags that contain it and,
 * first, the text itself as a new tag when no tag bears that name.
 */
export function listTagOptions(tags: readonly TagCount[], typed: string): TagOption[] {
  const q = fold(typed)
  const found: TagOption[] = tags
    .filter((tag) => fold(tag.label).includes(q))
    .map((tag) => ({ label: tag.label, count: tag.count }))
  if (!q || tags.some((tag) => fold(tag.label) === q)) return found
  return [{ label: typed.trim().replace(/\s+/g, ' '), count: null }, ...found]
}

/** The labels carried by at least one of the documents, each once. */
export function listCarriedLabels(documents: readonly { tags?: string[] }[]): string[] {
  return [...new Set(documents.flatMap((doc) => doc.tags ?? []))]
}

/** The chips a row shows, and how many labels it leaves out. */
export function splitChips(labels: readonly string[]): { shown: string[]; hidden: string[] } {
  return { shown: labels.slice(0, MAX_CHIPS), hidden: labels.slice(MAX_CHIPS) }
}
