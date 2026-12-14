/**
 * Ask, beside the scene. The panel belongs to the Ask feature and speaks in
 * refs of the document; this ties it to the page, whatever feeds the scene
 * (the analysis as parsed, or the draft): the quotes of the turn in view are
 * passed over with a highlighter, the sections read are lit where no model
 * writes an answer, and a citation or a section pointed at in the panel is
 * brought into view. It also tells the panel what the page knows: the
 * section of the selected block, to ask inside it, and what the document
 * holds, to offer first questions.
 */
import { computed, nextTick, onBeforeUnmount, watch, type ComputedRef, type Ref } from 'vue'
import type { Analysis } from '../../../shared/types'
import {
  penOf,
  useAskStore,
  type AskCitation,
  type AskLevel,
  type AskOutline,
  type AskRead,
  type AskScope,
  type AskTurn,
} from '@/features/ask'
import { useFeatureFlagStore } from '@/features/feature-flags'
import { indexBoxes } from '../scene/sceneModel'
import type { SceneElement, SceneQuote, SceneView } from '../scene/types'
import type { SceneFeed, SceneHandle } from './sceneFeed'

type AskProps = Readonly<{ analysis: Analysis }>

interface AskBindings {
  askOpen: Ref<boolean>
  scene: Ref<SceneHandle | null>
  view: Ref<SceneView>
  /** What the scene shows; read lazily, it is built after this. */
  feed: () => SceneFeed
}

const NONE: ReadonlySet<string> = new Set()
const HEADINGS: ReadonlySet<string> = new Set(['section_header', 'title'])

/** The heading an element is read under: itself when it is one, else the last one before it. */
export function findSection(elements: readonly SceneElement[], id: string): AskScope | null {
  const index = elements.findIndex((element) => element.id === id)
  for (let at = index; at >= 0; at -= 1) {
    const element = elements[at]
    if (!HEADINGS.has(element.type)) continue
    const title = element.text?.replace(/\s+/g, ' ').trim()
    // An element without a Docling ref cannot be named to the backend.
    return title && element.selfRef.startsWith('#/') ? { ref: element.selfRef, title } : null
  }
  return null
}

export function useAskMode(props: AskProps, bindings: AskBindings) {
  const store = useAskStore()
  const flags = useFeatureFlagStore()

  const available = computed(() => flags.isEnabled('askPanel'))
  const shown = computed(() => bindings.askOpen.value && available.value)
  const level = computed<AskLevel>(() => (flags.askLevel === 'answer' ? 'answer' : 'find'))
  /** Who the answers are written by, outside the machine: the panel names them. */
  const remote = computed(() => (level.value === 'answer' ? flags.askRemote : null))
  watch(available, (on) => {
    if (!on) bindings.askOpen.value = false
  })

  // One thread per analysis, read as soon as the analysis can be asked about.
  watch(
    () => [props.analysis.id, props.analysis.status, available.value] as const,
    ([id, status, on]) => {
      if (on && status === 'COMPLETED') void store.load(id)
      else store.reset()
    },
    { immediate: true },
  )
  onBeforeUnmount(() => store.reset())

  const idByRef = computed(
    () => new Map(bindings.feed().elements.map((element) => [element.selfRef, element.id])),
  )
  /** The turn whose marks are on the page, while the panel shows. */
  const turn = computed(() => (shown.value ? store.activeTurn : null))

  const reveal = useAskReveal(bindings, idByRef)
  leadToFirstPassage(turn, store, reveal)

  return {
    shown,
    level,
    remote,
    quotes: useQuotes(turn, idByRef),
    quoteFocus: computed(() => {
      const focus = store.focus
      return focus && focus.turnId === turn.value?.id ? { n: focus.n, tick: focus.tick } : null
    }),
    /** Where no model writes: the elements of the sections read, lit on the page. */
    highlightIds: computed<ReadonlySet<string>>(() => {
      if (turn.value?.level !== 'find') return NONE
      const refs = turn.value.reads.flatMap((read) => read.elementRefs)
      const ids = refs.flatMap((ref) => idByRef.value.get(ref) ?? [])
      return ids.length ? new Set(ids) : NONE
    }),
    /** The section of the single selected block: a question can be asked inside it. */
    scope: computed<AskScope | null>(() => {
      const { selectedIds, elements } = bindings.feed()
      return selectedIds.length === 1 ? findSection(elements, selectedIds[0]) : null
    }),
    outline: computed<AskOutline>(() => describeDocument(bindings.feed())),
    ...reveal,
  }
}

/**
 * The page answers: as a turn asked on this visit gets its first quote, the
 * page comes to it, once. Where no model writes, it comes to the first
 * section read when the turn ends. A turn read back from the conversation
 * moves nothing, and neither do the next quotes: the reader may be reading.
 */
function leadToFirstPassage(
  turn: ComputedRef<AskTurn | null>,
  store: ReturnType<typeof useAskStore>,
  reveal: ReturnType<typeof useAskReveal>,
): void {
  const led = new Set<string>()
  watch(
    () => {
      const now = turn.value
      return now ? ([now.id, now.state, now.citations.length] as const) : null
    },
    (now, before) => {
      const current = turn.value
      if (!now || !current) return
      const [id, state] = now
      const asked = state === 'running' || (before?.[0] === id && before[1] === 'running')
      if (!asked || led.has(id)) return
      // The first quote found in the document: one that was not leads nowhere sure.
      const first = current.citations.find(isVerified)
      if (first) {
        led.add(id)
        store.focusCitation(id, first.n)
        void reveal.revealCitation(first)
      } else if (state === 'done' && current.level === 'find' && current.reads.length) {
        led.add(id)
        void reveal.revealSection(current.reads[0])
      }
    },
  )
}

/** The citations of a turn, as the scene draws them. */
function useQuotes(
  turn: ComputedRef<{ citations: readonly AskCitation[] } | null>,
  idByRef: ComputedRef<ReadonlyMap<string, string>>,
): ComputedRef<readonly SceneQuote[]> {
  // A quote the server did not find in the document marks nothing on the
  // page: its source still leads to the block the model pointed at.
  return computed(() =>
    (turn.value?.citations ?? []).filter(isVerified).map((citation) => {
      const pen = penOf(citation.n)
      const id = idByRef.value.get(citation.ref)
      return {
        n: citation.n,
        color: pen.color,
        ink: pen.ink,
        strokes: citation.marks.map((mark) => ({ pageNumber: mark.page, rect: mark.rect })),
        elementIds: id ? [id] : [],
      }
    }),
  )
}

function isVerified(citation: AskCitation): boolean {
  return citation.verified
}

/** The headings of the document and the pages of its tables, in reading order. */
function describeDocument(feed: SceneFeed): AskOutline {
  const boxes = indexBoxes(feed.pages)
  const headings: string[] = []
  const tablePages: number[] = []
  for (const element of feed.elements) {
    if (element.type === 'section_header' && element.text) headings.push(element.text)
    const page = element.type === 'table' ? boxes.get(element.selfRef)?.[0]?.pageNumber : undefined
    if (page !== undefined) tablePages.push(page)
  }
  return { headings, tablePages }
}

function useAskReveal(bindings: AskBindings, idByRef: ComputedRef<ReadonlyMap<string, string>>) {
  /** A passage is shown on a full-size page: the Overview gives way to Page. */
  async function leaveOverview(): Promise<SceneHandle | null> {
    const scene = bindings.scene.value
    if (scene && bindings.view.value === 'overview') {
      scene.setView('page')
      // The column is drawn, then put back where it was left: the reveal comes after.
      await nextTick()
      await nextTick()
    }
    return scene
  }
  return {
    /** A citation was pointed at: its words on the page, else its block, else its page. */
    async revealCitation(citation: AskCitation): Promise<void> {
      const scene = await leaveOverview()
      if (!scene) return
      const id = idByRef.value.get(citation.ref)
      const [mark] = citation.marks
      if (mark) await scene.revealSpot(mark.page, mark.rect, id)
      else if (id) await scene.reveal(id)
      else if (citation.page !== null) scene.showPage(citation.page)
    },
    /** A section was pointed at: its heading, else the first of its elements, else its page. */
    async revealSection(read: AskRead): Promise<void> {
      const scene = await leaveOverview()
      if (!scene) return
      const id = [read.ref, ...read.elementRefs]
        .map((ref) => idByRef.value.get(ref))
        .find((candidate) => candidate !== undefined)
      if (id) await scene.reveal(id)
      else scene.showPage(read.pageStart)
    },
  }
}
