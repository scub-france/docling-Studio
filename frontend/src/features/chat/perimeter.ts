/**
 * The perimeter of a conversation: what its next question is asked over.
 * One choice among the whole library, one tag, or one document.
 */
import type { OpenConversation, Perimeter, PerimeterChoice, PerimeterOffer } from './types'

export const LIBRARY: Perimeter = { kind: 'library' }

/** Two perimeters that ask over the same thing. */
export function samePerimeter(a: Perimeter, b: Perimeter): boolean {
  return (
    a.kind === b.kind &&
    (a.tag ?? null) === (b.tag ?? null) &&
    (a.documentId ?? null) === (b.documentId ?? null)
  )
}

/**
 * Whether two perimeters read as the same on screen: a turn records the kind
 * and the label of its perimeter, not its key, so this is how a turn is
 * compared with the next, and with what the next question will be asked over.
 */
export function sameSaid(
  a: { kind: string; label: string },
  b: { kind: string; label: string },
): boolean {
  return a.kind === b.kind && (a.kind === 'library' || a.label === b.label)
}

export interface MenuRow {
  /** Unique in the menu: what the active option is known by. */
  id: string
  group: 'library' | 'tag' | 'document'
  choice: PerimeterChoice
  /** Shown at the right of a row: documents under a tag, pages of a document. */
  count: number | null
  current: boolean
}

/** Text folded to compare what is typed with a label, whatever the case and accents. */
export function fold(text: string): string {
  return text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().trim()
}

/**
 * The rows of the perimeter menu, in order: the whole library, the tags, then
 * the documents. The server filters tags and documents by the text typed;
 * the library row is kept while what is typed can still mean it, and
 * documents are only listed once something is typed.
 */
export function buildMenuRows(
  offer: PerimeterOffer,
  typed: string,
  libraryName: string,
  current: Perimeter,
): MenuRow[] {
  const q = fold(typed)
  const rows: MenuRow[] = []
  const add = (
    id: string,
    group: MenuRow['group'],
    choice: PerimeterChoice,
    count: number | null,
  ) => rows.push({ id, group, choice, count, current: samePerimeter(choice.perimeter, current) })

  if (!q || fold(libraryName).includes(q)) {
    add('library', 'library', { perimeter: LIBRARY, label: '', size: offer.library.size }, null)
  }
  for (const tag of offer.tags) {
    const choice = {
      perimeter: { kind: 'tag', tag: tag.key } as const,
      label: tag.label,
      size: tag.size,
    }
    add(`tag:${tag.key}`, 'tag', choice, tag.size)
  }
  if (q) {
    for (const doc of offer.documents) {
      const perimeter = { kind: 'document', documentId: doc.documentId } as const
      add(
        `doc:${doc.documentId}`,
        'document',
        { perimeter, label: doc.title, size: 1 },
        doc.pageCount,
      )
    }
  }
  return rows
}

/** What is known of the size of a perimeter, from the freshest source to the oldest. */
export interface SizeSources {
  /** The readable documents of the library, when the server said. */
  library: number | null
  /** The size the menu gave with the perimeter last chosen. */
  chosen: number | null
  /** The turns of the conversation, oldest first: each recorded its perimeter. */
  turns: readonly { perimeter: { kind: string; label: string; size: number } }[]
}

/**
 * How many documents a perimeter holds, or null when nothing said so. One
 * document is one; the library is counted afresh; a tag is as large as when
 * it was chosen, or as the last turn asked over it found it.
 */
export function sizeOfPerimeter(
  said: { kind: string; label: string },
  sources: SizeSources,
): number | null {
  if (said.kind === 'document') return 1
  const recorded = [...sources.turns].reverse().find((turn) => sameSaid(turn.perimeter, said))
  const fromTurn = recorded ? recorded.perimeter.size : null
  if (said.kind === 'library') return sources.library ?? sources.chosen ?? fromTurn
  return sources.chosen ?? fromTurn
}

/** What the next question of a conversation is asked over, as it can be said. */
export function choiceOf(open: OpenConversation, library: number | null): PerimeterChoice {
  const { perimeter: chosen, perimeterLabel: label } = open.conversation
  const size = sizeOfPerimeter(
    { kind: chosen.kind, label },
    { library, chosen: open.chosenSize, turns: open.turns },
  )
  return { perimeter: chosen, label, size }
}
