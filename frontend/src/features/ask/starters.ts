/**
 * The questions offered before the first one is asked: written from what the
 * document holds (a table, a section), so that they can be answered.
 */

/** What the panel is told of the document to write its first questions. */
export interface AskOutline {
  /** The section headings, in reading order. */
  headings: readonly string[]
  /** The page of each table, in reading order. */
  tablePages: readonly number[]
}

type Translate = (key: string, params?: Record<string, string | number>) => string

/** Longer than this, a heading does not fit on a button. */
const MAX_HEADING = 48

function trimHeading(heading: string): string {
  const text = heading.replace(/\s+/g, ' ').trim()
  return text.length > MAX_HEADING ? `${text.slice(0, MAX_HEADING - 1).trimEnd()}…` : text
}

/** Up to three questions: about a table, about a section, about the whole. */
export function starterQuestions(outline: AskOutline, t: Translate): string[] {
  const questions: string[] = []
  const [tablePage] = outline.tablePages
  if (tablePage !== undefined) questions.push(t('ask.starter.table', { page: tablePage }))
  const headings = outline.headings.map(trimHeading).filter(Boolean)
  // A heading from the middle of the document: the first ones are often a
  // title or an abstract, the last ones references.
  const heading = headings[Math.floor(headings.length / 2)]
  if (heading) questions.push(t('ask.starter.section', { title: heading }))
  questions.push(t('ask.starter.about'))
  return questions
}
