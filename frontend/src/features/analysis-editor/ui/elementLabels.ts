import { useI18n } from '../../../shared/i18n'
import type { EditorElement } from '../types'

/** Human names of editor elements, translated: "Heading 2", "Paragraph", "Table". */
export function useElementLabels() {
  const { t } = useI18n()

  function typeLabel(element: Pick<EditorElement, 'type' | 'headingLevel'>): string {
    if (element.type === 'section_header') {
      return t('analysisEditor.headingN', { n: element.headingLevel ?? 1 })
    }
    const key = `analysisEditor.type.${element.type}`
    const label = t(key)
    return label === key ? element.type.replace(/_/g, ' ') : label
  }

  function excerpt(text: string | null, max = 80): string {
    const flat = (text ?? '').replace(/\s+/g, ' ').trim()
    return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat
  }

  /** "Heading 1: Analysis editor", the accessible name of a block or a row. */
  function describe(element: EditorElement): string {
    const text = excerpt(element.text)
    return text ? `${typeLabel(element)}: ${text}` : typeLabel(element)
  }

  return { typeLabel, excerpt, describe }
}
