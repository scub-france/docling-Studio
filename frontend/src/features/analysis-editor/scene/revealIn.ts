import { computeRevealScroll } from '../editorView'

/**
 * Scroll `scroller` so `el` shows clear of the bar and the dock, centred when
 * it has to move. Only `scroller` moves: `scrollIntoView` would also scroll
 * the clipped containers around the scene.
 */
export function revealIn(scroller: HTMLElement, el: HTMLElement, smooth: boolean): void {
  const top =
    el.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop
  const target = computeRevealScroll(
    { top, bottom: top + el.offsetHeight },
    { scrollTop: scroller.scrollTop, height: scroller.clientHeight },
  )
  if (target === null) return
  if (typeof scroller.scrollTo === 'function') {
    scroller.scrollTo({ top: target, behavior: smooth ? 'smooth' : 'auto' })
  } else {
    scroller.scrollTop = target
  }
}
