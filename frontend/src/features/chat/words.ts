import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'

/** Whether `n` of something is said in the singular: French counts 0 as one, English does not. */
export function isSingular(n: number, locale: string): boolean {
  return locale === 'fr' ? n < 2 : n === 1
}

/** The words Chat counts and names things with: "12 documents", "Whole library · 206 documents". */
export function useChatWords() {
  const { t } = useI18n()

  /** The `.one` or the `.many` form of a key, for `n`. */
  const plural = (key: string, n: number, params: Record<string, string | number> = {}): string =>
    t(`${key}.${isSingular(n, appLocale.value) ? 'one' : 'many'}`, { n, ...params })

  /** "1 document", "12 documents". */
  const count = (n: number): string => plural('chat.documents', n)

  /** The library by its name; a tag or a document by its label. */
  const name = (kind: string, label: string): string =>
    kind === 'library' ? t('chat.perimeter.library') : label

  /** The name of a perimeter, and its size when it is known. */
  const say = (kind: string, label: string, size: number | null): string =>
    size === null ? name(kind, label) : `${name(kind, label)} · ${count(size)}`

  return { plural, count, name, say }
}
