/**
 * The block panel of the analysis workspace: the drawer on the right that
 * shows the text and the details of the selected element, in read and in
 * edit mode. It opens by itself when a block is picked in Page view, where
 * nothing else shows the text of a block. Closing it by hand says "not
 * now": the choice is remembered, and the panel then waits to be asked for
 * (Details, Edit text). On the right there is one drawer at a time: Ask, the
 * history or the confidence panel takes its place when it opens.
 */
import { nextTick, ref, watch, type Ref } from 'vue'
import { useStoredSwitch } from '../../../shared/composables/useStoredSwitch'
import { STORAGE_KEYS } from '../../../shared/storage/keys'

interface PanelBindings {
  askOpen: Ref<boolean>
  historyOpen: Ref<boolean>
  confidenceOpen: Ref<boolean>
}

export function useBlockPanel(bindings: PanelBindings) {
  const open = ref(false)
  /** The reader wants the panel to follow the selection. */
  const wanted = useStoredSwitch(STORAGE_KEYS.blockPanel, true)
  const drawer = ref<{ focusText(): Promise<void> } | null>(null)

  function show(): void {
    bindings.askOpen.value = false
    bindings.historyOpen.value = false
    bindings.confidenceOpen.value = false
    open.value = true
  }
  // One drawer on the right at a time.
  watch(
    [bindings.askOpen, bindings.historyOpen, bindings.confidenceOpen],
    ([ask, history, confidence]) => {
      if (ask || history || confidence) open.value = false
    },
  )

  return {
    open,
    drawer,
    /**
     * A block was picked in Page view: the panel comes, unless it was sent
     * away, or Ask, the history or the confidence panel holds the right side
     * (they were opened on purpose).
     */
    followPick(): void {
      const held =
        bindings.askOpen.value || bindings.historyOpen.value || bindings.confidenceOpen.value
      if (wanted.value && !held) show()
    },
    /** Details: open or close, and remember which. */
    toggle(): void {
      if (open.value) open.value = false
      else show()
      wanted.value = open.value
    },
    /** Closed by its cross: it waits to be asked for. */
    dismiss(): void {
      open.value = false
      wanted.value = false
    },
    /** Closed for now (Escape), without changing what the reader wants. */
    hide(): void {
      open.value = false
    },
    /** Open with the cursor in the text of the selected element (edit mode). */
    async openText(): Promise<void> {
      show()
      wanted.value = true
      await nextTick()
      await drawer.value?.focusText()
    },
  }
}
