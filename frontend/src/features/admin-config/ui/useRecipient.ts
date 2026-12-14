import { computed, type ComputedRef } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { findProvider, readHost } from '../providers'
import { useAdminConfigStore } from '../store'
import type { AskProvider } from '../types'

/**
 * Who the passages of a hosted provider go to, in words: its company, else
 * the host of the `custom` address typed, else "this server". The notice and
 * the panel head both say it, so it is worded here once.
 */
export function useRecipient(provider: () => AskProvider): ComputedRef<string> {
  const store = useAdminConfigStore()
  const { t } = useI18n()
  return computed(
    () =>
      findProvider(provider()).company ??
      readHost(store.form.customBaseUrl) ??
      t('settings.reasoning.customRecipient'),
  )
}
