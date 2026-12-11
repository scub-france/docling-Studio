/**
 * The text of an answer, cut into what the panel draws: plain words, the
 * quoted words (passed over with the pen of their citation) and the numbered
 * marks the server put in it, `⟦1⟧`, `⟦2⟧`: brackets the model cannot write,
 * so a `[3]` of its own prose (a reference of the paper) stays text.
 */

export type AnswerPart =
  | { kind: 'text'; text: string }
  | { kind: 'quote'; text: string; n: number }
  | { kind: 'cite'; n: number }

interface Quoted {
  n: number
  quote: string
}

const MARK = /⟦(\d+)⟧/g
/** A mark the stream has not finished writing: `⟦`, `⟦1`. */
const OPEN_MARK = /⟦\d*$/
/** Shorter than this, a quote would light up words all over the answer. */
const MIN_QUOTE = 3

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** Finds a quote whatever its case and however its spaces were written. */
function quotePattern(quote: string): RegExp | null {
  const words = quote.trim().split(/\s+/).filter(Boolean).map(escapeRegExp)
  const pattern = words.join('\\s+')
  return pattern.length >= MIN_QUOTE ? new RegExp(pattern, 'i') : null
}

/** Cut a run of plain text around the quotes found in it, the earliest first. */
function splitQuotes(text: string, quotes: readonly Quoted[]): AnswerPart[] {
  const parts: AnswerPart[] = []
  let rest = text
  while (rest) {
    let first: { index: number; length: number; n: number } | null = null
    for (const { n, quote } of quotes) {
      const match = quotePattern(quote)?.exec(rest)
      if (!match) continue
      // Of two quotes starting at the same place, the longer one wins.
      const better =
        !first ||
        match.index < first.index ||
        (match.index === first.index && match[0].length > first.length)
      if (better) first = { index: match.index, length: match[0].length, n }
    }
    if (!first) break
    if (first.index > 0) parts.push({ kind: 'text', text: rest.slice(0, first.index) })
    parts.push({
      kind: 'quote',
      text: rest.slice(first.index, first.index + first.length),
      n: first.n,
    })
    rest = rest.slice(first.index + first.length)
  }
  if (rest) parts.push({ kind: 'text', text: rest })
  return parts
}

/**
 * The parts of an answer, in order. `quotes` are the citations known so far:
 * their words are found in the text and tied to their number. While the
 * answer is still being written (`live`), a mark cut by the stream is held
 * back until its bracket closes.
 */
export function splitAnswer(
  answer: string,
  quotes: readonly Quoted[] = [],
  live = false,
): AnswerPart[] {
  const text = live ? answer.replace(OPEN_MARK, '') : answer
  const parts: AnswerPart[] = []
  let cursor = 0
  for (const match of text.matchAll(MARK)) {
    const before = text.slice(cursor, match.index)
    if (before) parts.push(...splitQuotes(before, quotes))
    parts.push({ kind: 'cite', n: Number(match[1]) })
    cursor = match.index + match[0].length
  }
  const tail = text.slice(cursor)
  if (tail) parts.push(...splitQuotes(tail, quotes))
  return parts
}

/** A piece of a snippet; `hit` when it is one of the question's words. */
export interface SnippetPart {
  text: string
  hit: boolean
}

// Words that say nothing of what is asked, in the two languages of the app.
const STOP_WORDS: ReadonlySet<string> = new Set(
  (
    'les des une que qui quoi quel quelle quels quelles est sont dans pour par sur avec sans ' +
    'aux ces ses son leur leurs plus mais donc car pas ' +
    'the and for are was were what which who how why does did this that these those with from ' +
    'into about has have had not can its their there'
  ).split(' '),
)

/** The words of a question worth pointing out in a text. */
export function questionTerms(question: string): string[] {
  const words = question.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []
  return [...new Set(words.filter((word) => word.length >= 3 && !STOP_WORDS.has(word)))]
}

/**
 * A snippet cut around the words of the question it holds. A word counts when
 * it starts like a term of the question, so a plural or a conjugated form
 * lights up too.
 */
export function highlightTerms(snippet: string, question: string): SnippetPart[] {
  const terms = questionTerms(question)
  if (!snippet || !terms.length) return snippet ? [{ text: snippet, hit: false }] : []
  const pattern = new RegExp(
    `(?<![\\p{L}\\p{N}])(?:${terms.map(escapeRegExp).join('|')})[\\p{L}\\p{N}]*`,
    'giu',
  )
  const parts: SnippetPart[] = []
  let cursor = 0
  for (const match of snippet.matchAll(pattern)) {
    if (match.index > cursor) parts.push({ text: snippet.slice(cursor, match.index), hit: false })
    parts.push({ text: match[0], hit: true })
    cursor = match.index + match[0].length
  }
  if (cursor < snippet.length) parts.push({ text: snippet.slice(cursor), hit: false })
  return parts
}
