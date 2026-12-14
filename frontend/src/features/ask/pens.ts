/**
 * The highlighter pens: each citation number has its colour, the same in the
 * answer, in its source and on the page. The colours are written out, not
 * taken from the theme: they are drawn on the white PDF page, and a pen keeps
 * its colour whatever the theme.
 */
export interface AskPen {
  /** The ink laid on the page and behind the quoted words. */
  color: string
  /** Text written on that ink. */
  ink: string
}

export const ASK_PENS: readonly AskPen[] = [
  { color: '#ffe14d', ink: '#7a5a00' },
  { color: '#ff9ec4', ink: '#8a1a4b' },
  { color: '#a8ec8f', ink: '#22601a' },
  { color: '#9ad8ff', ink: '#0f4f77' },
]

/** The pen of citation `n` (from 1): four pens, taken in turn. */
export function penOf(n: number): AskPen {
  const index = Number.isFinite(n) ? Math.max(0, Math.floor(n) - 1) : 0
  return ASK_PENS[index % ASK_PENS.length]
}

/** The pen as CSS variables, for whatever draws with it. */
export function penStyle(n: number): Record<string, string> {
  const pen = penOf(n)
  return { '--pen': pen.color, '--pen-ink': pen.ink }
}
