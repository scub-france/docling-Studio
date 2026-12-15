/**
 * The words of a question, pointed out in the snippet of a candidate section.
 */

import { escapeRegExp } from '@/shared/answerText'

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
