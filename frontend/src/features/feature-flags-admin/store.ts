import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { useFeatureFlagStore } from '@/features/feature-flags'
import {
  deleteFeatureFlagOverrides,
  fetchFeatureFlagsAdmin,
  upsertFeatureFlagOverride,
} from './api'
import type {
  FeatureFlagAdminView,
  FlagAdminQuery,
  FlagOverrideScope,
  FlagValueScalar,
} from './types'

export const useFeatureFlagsAdminStore = defineStore('feature-flags-admin', () => {
  const view = ref<FeatureFlagAdminView | null>(null)
  const loading = ref(false)
  const loadError = ref<string | null>(null)
  const saveError = ref<string | null>(null)
  const savingKeys = ref<string[]>([])
  const resettingScope = ref(false)

  const activeScopeOverrideCount = computed(() => {
    if (!view.value) return 0
    return view.value.flags.filter((flag) => flag.scopeOverrideValue !== null).length
  })

  function isSaving(flagKey: string): boolean {
    return savingKeys.value.includes(flagKey)
  }

  function addSavingKey(flagKey: string): void {
    if (!savingKeys.value.includes(flagKey)) {
      savingKeys.value = [...savingKeys.value, flagKey]
    }
  }

  function removeSavingKey(flagKey: string): void {
    savingKeys.value = savingKeys.value.filter((k) => k !== flagKey)
  }

  async function syncLiveFlags(): Promise<void> {
    try {
      const featureStore = useFeatureFlagStore()
      await featureStore.reload()
    } catch {
      // Live reload failure should not discard a successfully persisted override
    }
  }

  async function load(query?: FlagAdminQuery): Promise<void> {
    loading.value = true
    loadError.value = null
    saveError.value = null
    try {
      view.value = await fetchFeatureFlagsAdmin(query)
    } catch (e) {
      loadError.value = e instanceof Error ? e.message : 'Failed to load feature flags'
    } finally {
      loading.value = false
    }
  }

  async function selectScope(
    scopeType: FlagOverrideScope,
    orgId?: string,
    userId?: string,
  ): Promise<void> {
    const resolvedOrg =
      scopeType === 'global'
        ? ''
        : (orgId ?? view.value?.target.orgId ?? view.value?.allowedOrgId ?? '')
    const resolvedUser = scopeType === 'user' ? (userId ?? view.value?.target.userId ?? '') : ''

    await load({
      scopeType,
      orgId: resolvedOrg || undefined,
      userId: resolvedUser || undefined,
    })
  }

  async function saveOverride(flagKey: string, value: FlagValueScalar): Promise<boolean> {
    const current = view.value
    if (!current || current.readOnly) return false

    const { scopeType, orgId, userId } = current.target
    if (scopeType === 'user' && !userId.trim()) {
      saveError.value = 'User ID is required for user-scoped overrides'
      return false
    }

    addSavingKey(flagKey)
    saveError.value = null
    try {
      view.value = await upsertFeatureFlagOverride({
        scopeType,
        orgId,
        userId,
        flagKey,
        value,
      })
      await syncLiveFlags()
      return true
    } catch (e) {
      saveError.value = e instanceof Error ? e.message : `Failed to save override for ${flagKey}`
      return false
    } finally {
      removeSavingKey(flagKey)
    }
  }

  async function clearOverride(flagKey: string): Promise<boolean> {
    const current = view.value
    if (!current || current.readOnly) return false

    const { scopeType, orgId, userId } = current.target
    addSavingKey(flagKey)
    saveError.value = null
    try {
      view.value = await deleteFeatureFlagOverrides({
        scopeType,
        orgId,
        userId,
        flagKey,
      })
      await syncLiveFlags()
      return true
    } catch (e) {
      saveError.value = e instanceof Error ? e.message : `Failed to clear override for ${flagKey}`
      return false
    } finally {
      removeSavingKey(flagKey)
    }
  }

  async function resetCurrentScope(): Promise<boolean> {
    const current = view.value
    if (!current || current.readOnly) return false

    const { scopeType, orgId, userId } = current.target
    resettingScope.value = true
    saveError.value = null
    try {
      view.value = await deleteFeatureFlagOverrides({
        scopeType,
        orgId,
        userId,
      })
      await syncLiveFlags()
      return true
    } catch (e) {
      saveError.value = e instanceof Error ? e.message : 'Failed to reset scope overrides'
      return false
    } finally {
      resettingScope.value = false
    }
  }

  return {
    view,
    loading,
    loadError,
    saveError,
    savingKeys,
    resettingScope,
    activeScopeOverrideCount,
    isSaving,
    load,
    selectScope,
    saveOverride,
    clearOverride,
    resetCurrentScope,
  }
})
