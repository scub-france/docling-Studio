import { inject, provide, type ComputedRef, type InjectionKey, type Ref } from 'vue'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import type { SceneBox } from './sceneModel'
import type { SceneConfidence, SceneElement, SceneQuote, SceneVeil } from './types'

/**
 * What every part of the scene reads and does: the pages draw their blocks
 * and their reading line from it, the rows of Side by side too. The scene
 * provides it once instead of passing the same dozen props down each view.
 */
export interface SceneContext {
  documentId: Ref<string>
  /** The document's PDF, loaded once by the scene; null until it is ready. */
  pdfDocument: Ref<PDFDocumentProxy | null>
  /** The PDF is unusable: pages draw the server-rendered PNG instead. */
  pdfFailed: Ref<boolean>
  elementById: ComputedRef<ReadonlyMap<string, SceneElement>>
  elementByRef: ComputedRef<ReadonlyMap<string, SceneElement>>
  boxesByRef: ComputedRef<ReadonlyMap<string, readonly SceneBox[]>>
  /** Rank of each element with a box in the reading order, from 1, and how many there are. */
  ranks: ComputedRef<ReadonlyMap<string, number>>
  rankCount: ComputedRef<number>
  selected: ComputedRef<ReadonlySet<string>>
  changed: ComputedRef<ReadonlySet<string>>
  highlighted: ComputedRef<ReadonlySet<string>>
  veilsByPage: ComputedRef<ReadonlyMap<number, readonly SceneVeil[]>>
  /** The quotes passed over with a highlighter on the pages. */
  quotes: ComputedRef<readonly SceneQuote[]>
  /** Changes each time a quote is pointed at: its strokes are drawn again. */
  quoteTick: (n: number) => number
  /** The element under the pointer: its block, its station and its row light together. */
  hoveredId: Ref<string | null>
  readingLine: Ref<boolean>
  /**
   * While the reading line shows: the element in focus (under the pointer,
   * else the single selected one) and the elements read just before and just
   * after it. Their blocks light up with their rank, on whichever page they are.
   */
  readingFocus: ComputedRef<{ id: string; before: string | null; after: string | null } | null>
  /** Docling's confidence scores to draw; null when the analysis has none. */
  confidence: ComputedRef<SceneConfidence | null>
  /** Every block is outlined, tinted by its type, not only the picked ones. */
  showBlocks: Ref<boolean>
  /** Off while the scene loads: the pages show, their blocks do not react. */
  interactive: ComputedRef<boolean>
  readonly: ComputedRef<boolean>
  /** Changes each time the reading line should glint again. */
  glintKey: Ref<number>
  /** Accessible name of a block or a row. */
  describe: (element: SceneElement) => string
  /** A block, a station or a row was clicked; `additive` with Shift, Ctrl or Cmd. */
  pick: (id: string, additive: boolean, from: 'page' | 'overview') => void
  hover: (id: string | null) => void
  editText: (id: string, text: string) => void
  /** Read `id` just before or just after `targetId`. */
  move: (id: string, targetId: string, placement: 'before' | 'after') => void
  /** Open a table element at full size (read mode). */
  viewTable: (id: string) => void
  rasterError: (source: 'pdf' | 'image') => void
}

const SCENE: InjectionKey<SceneContext> = Symbol('analysis-scene')

export function provideSceneContext(context: SceneContext): void {
  provide(SCENE, context)
}

export function useSceneContext(): SceneContext {
  const context = inject(SCENE, null)
  if (!context) throw new Error('A part of the analysis scene is used outside AnalysisScene')
  return context
}
