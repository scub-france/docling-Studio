import type { Page } from '../../../shared/types'
import type { SceneElement, SceneVeil, SceneView } from '../scene/types'
import type { StructureNode } from './StructureDrawer.vue'

/**
 * What one mode hands the scene: the read mode (the analysis as parsed) and
 * the edit mode (the draft) each build one, and the workspace binds the scene
 * to whichever is active. The scene stays mounted when the feed changes, so
 * the page in view, the scroll and the zoom never move.
 */
export interface SceneFeed {
  pages: readonly Page[]
  /** The elements in reading order. */
  elements: readonly SceneElement[]
  selectedIds: readonly string[]
  changedIds: ReadonlySet<string>
  veils: readonly SceneVeil[]
  markdown: string | null
  /** The outline the structure drawer shows for this mode. */
  structure: { nodes: readonly StructureNode[]; loading: boolean; failed: boolean }
  /** A block, a station or a row was clicked; `additive` only counts in edit mode. */
  pick: (id: string, additive: boolean) => void
  clear: () => void
}

/** What the modes ask of the mounted scene. */
export interface SceneHandle {
  reveal(id: string): Promise<void>
  /** Bring a spot of a page into view; `rect` in fractions of the page, `id` the element it is in. */
  revealSpot(
    pageNumber: number,
    rect: readonly [number, number, number, number],
    id?: string,
  ): Promise<void>
  setView(view: SceneView): void
  showPage(pageNumber: number): void
}

/** Keys typed in a field belong to the field: neither mode's shortcuts take them. */
export function isInField(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement &&
    Boolean(target.closest('input, textarea, select, [contenteditable="true"]'))
  )
}
