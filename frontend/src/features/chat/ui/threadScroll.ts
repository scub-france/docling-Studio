/**
 * Where the thread of a conversation is scrolled, and where the focus goes
 * back to in it: DOM concerns of the Chat page, kept out of its component.
 */
import { nextTick, ref, watch, type Ref, type WatchSource } from 'vue'
import type { CitationAt } from '../types'

/** How near the bottom, in pixels, the reader still follows a turn as it grows. */
const FOLLOW_SLACK = 48

/**
 * Keep the bottom of the thread in view: always when `opens` changes (a
 * conversation opens, a question is asked), and when `grows` changes (the
 * turn that runs grows) only while the reader is at the bottom already.
 */
export function useThreadScroll(
  scroll: Ref<HTMLElement | null>,
  { opens, grows }: { opens: WatchSource; grows: WatchSource },
) {
  const following = ref(true)

  /** On every scroll of the thread: is the reader at its bottom? */
  function followIfAtBottom(): void {
    const el = scroll.value
    if (el) following.value = el.scrollHeight - el.scrollTop - el.clientHeight <= FOLLOW_SLACK
  }

  function toBottom(): void {
    void nextTick(() => scroll.value?.scrollTo?.({ top: scroll.value.scrollHeight }))
  }

  watch(opens, () => {
    following.value = true
    toBottom()
  })
  watch(grows, () => {
    if (following.value) toBottom()
  })

  return { followIfAtBottom }
}

/** Put the focus on the clipping of a citation in the thread, else on its mark in the answer. */
export async function focusCitation(root: HTMLElement | null, at: CitationAt): Promise<void> {
  await nextTick()
  const turn = root?.querySelector(`[data-e2e="chat-turn"][data-id="${at.turnId}"]`)
  const clip = `[data-e2e="chat-clip"][data-n="${at.n}"] [data-e2e="chat-clip-open"]`
  const mark = `[data-e2e="chat-cite"][data-n="${at.n}"]`
  const target = turn?.querySelector<HTMLElement>(clip) ?? turn?.querySelector<HTMLElement>(mark)
  target?.focus()
}
