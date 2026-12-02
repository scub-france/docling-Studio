import { computed, type ComputedRef } from 'vue'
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
