import { computed, type ComputedRef } from 'vue'
import type { OpenFeatureQuotaKeyName, OpenFeatureQuotaValueMap } from './openfeatureClient'
import { useFeatureFlagStore, type FeatureFlag, type FeatureFlagResolutionDetails } from './store'

export function useFeatureFlag(flag: FeatureFlag): ComputedRef<boolean> {
  const store = useFeatureFlagStore()
  return computed(() => store.isEnabled(flag))
}

export function useFeatureFlagDetails(
  flag: FeatureFlag,
): ComputedRef<FeatureFlagResolutionDetails> {
  const store = useFeatureFlagStore()
  return computed(() => store.getResolutionDetails(flag))
}

export function useFeatureQuota<K extends OpenFeatureQuotaKeyName>(
  quota: K,
): ComputedRef<OpenFeatureQuotaValueMap[K]> {
  const store = useFeatureFlagStore()
  return computed(() => store[quota])
}
