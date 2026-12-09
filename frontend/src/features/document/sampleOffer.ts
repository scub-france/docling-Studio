import { computed, ref, type ComputedRef } from 'vue'

import { useFeatureFlagStore } from '@/features/feature-flags'
import { STORAGE_KEYS } from '../../shared/storage/keys'
import { useDocumentStore } from './store'

function readDismissed(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEYS.sampleDismissed) === 'on'
  } catch {
    return false
  }
}

/**
 * Whether the sample document is offered (#458): the backend ships one, the
 * library is known to be empty, and this viewer has not waved it away.
 */
export function useSampleOffer(): { offered: ComputedRef<boolean>; dismiss: () => void } {
  const flags = useFeatureFlagStore()
  const documents = useDocumentStore()
  const dismissed = ref(readDismissed())

  const offered = computed(
    () =>
      flags.isEnabled('sampleDocument') &&
      !dismissed.value &&
      documents.loaded &&
      !documents.loading &&
      documents.documents.length === 0,
  )

  function dismiss(): void {
    dismissed.value = true
    try {
      localStorage.setItem(STORAGE_KEYS.sampleDismissed, 'on')
    } catch {
      // Private browsing: the offer comes back on the next visit.
    }
  }

  return { offered, dismiss }
}
