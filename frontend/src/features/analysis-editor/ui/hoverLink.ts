import { inject, provide, ref, type InjectionKey, type Ref } from 'vue'

/**
 * The element under the pointer, shared by the page and the structure tree:
 * hovering a block lights its row, and hovering a row lights its block.
 */
interface HoverLink {
  hoveredId: Readonly<Ref<string | null>>
  setHovered: (id: string | null) => void
}

const HOVER_LINK: InjectionKey<HoverLink> = Symbol('analysis-editor-hover')

/** Called by the editor: its page views and tree rows then share one hover. */
export function provideHoverLink(): HoverLink {
  const hoveredId = ref<string | null>(null)
  const link: HoverLink = {
    hoveredId,
    setHovered: (id) => {
      hoveredId.value = id
    },
  }
  provide(HOVER_LINK, link)
  return link
}

/** The editor's hover; outside an editor, a hover of its own that nothing else reads. */
export function useHoverLink(): HoverLink {
  return (
    inject(HOVER_LINK, null) ?? {
      hoveredId: ref<string | null>(null),
      setHovered: () => {},
    }
  )
}
