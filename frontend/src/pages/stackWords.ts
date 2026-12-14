import { computed } from 'vue'

import { appLocale } from '../shared/appConfig'
import { useI18n } from '../shared/i18n'

/** The words of the home page's table: months, counts of documents and of pages. */
export function useStackWords() {
  const { t } = useI18n()
  const monthFormat = computed(
    () => new Intl.DateTimeFormat(appLocale.value, { month: 'long', year: 'numeric' }),
  )

  function formatMonth(date: Date): string {
    const label = monthFormat.value.format(date)
    return label.charAt(0).toUpperCase() + label.slice(1)
  }

  function formatCount(count: number): string {
    return t(count === 1 ? 'home.stacks.document' : 'home.stacks.documents', { count })
  }

  function formatPages(pageCount: number | null): string {
    return t('home.stacks.pages', { count: pageCount ?? '?' })
  }

  return { formatMonth, formatCount, formatPages }
}
