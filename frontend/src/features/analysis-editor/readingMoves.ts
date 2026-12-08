import type { EditorElement } from './types'

/**
 * Read earlier and Read later, as pure functions: the `moveElement` target
 * that puts an element one step earlier or later in the reading order.
 */

export type MoveDirection = 'earlier' | 'later'

export interface MoveTarget {
  targetElementId: string
  placement: 'before' | 'after'
}

/** Every element under `id` in the document tree, at any depth. */
export function collectDescendants(
  elementsById: ReadonlyMap<string, Pick<EditorElement, 'children'>>,
  id: string,
): Set<string> {
  const descendants = new Set<string>()
  const visit = (parent: string): void => {
    elementsById.get(parent)?.children.forEach((child) => {
      if (descendants.has(child)) return
      descendants.add(child)
      visit(child)
    })
  }
  visit(id)
  return descendants
}

/**
 * Just before the element read before `id` (placement `before`), or just
 * after the one read after it (placement `after`). `ordered` holds the
 * elements that have a box on a page, in reading order: the ones the reading
 * line shows. The element's own descendants are skipped, so a section heading
 * never lands inside its own section. Null at either end, or when `id` is not
 * on the line.
 */
export function findMoveTarget(
  ordered: readonly string[],
  id: string,
  direction: MoveDirection,
  descendants: ReadonlySet<string> = new Set(),
): MoveTarget | null {
  const index = ordered.indexOf(id)
  if (index < 0) return null
  const step = direction === 'earlier' ? -1 : 1
  for (let i = index + step; i >= 0 && i < ordered.length; i += step) {
    if (descendants.has(ordered[i])) continue
    return {
      targetElementId: ordered[i],
      placement: direction === 'earlier' ? 'before' : 'after',
    }
  }
  return null
}
