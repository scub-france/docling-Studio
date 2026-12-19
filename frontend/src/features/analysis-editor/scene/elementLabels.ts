import { useI18n } from '../../../shared/i18n'

type Labelled = { type: string; headingLevel: number | null; text?: string | null }

/** Human names of elements, translated: "Heading 2", "Paragraph", "Table". */
export function useElementLabels() {
  const { t } = useI18n()

  function typeLabel(element: Labelled): string {
    // The read view does not know the level of a heading: it names it plainly.
    if (element.type === 'section_header' && element.headingLevel !== null) {
      return t('analysisEditor.headingN', { n: element.headingLevel })
    }
    const key = `analysisEditor.type.${element.type}`
    const label = t(key)
    return label === key ? element.type.replace(/_/g, ' ') : label
  }

  function excerpt(text: string | null | undefined, max = 80): string {
    const flat = (text ?? '').replace(/\s+/g, ' ').trim()
    return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat
  }

  /** "Heading 1: Analysis editor", the accessible name of a block or a row. */
  function describe(element: Labelled): string {
    const text = excerpt(element.text)
    return text
      ? t('analysisEditor.describe', { type: typeLabel(element), text })
      : typeLabel(element)
  }

  return { typeLabel, excerpt, describe }
}
