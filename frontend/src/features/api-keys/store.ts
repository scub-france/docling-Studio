import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { toErrorMessage } from '@/shared/api/errorMessage'
import * as api from './api'
import {
  getApiKeyStatus,
  type ApiKeyCreateInput,
  type ApiKeyCreateResponse,
  type ApiKeyMetadata,
} from './types'

export const useApiKeysStore = defineStore('api-keys', () => {
  const keys = ref<ApiKeyMetadata[]>([])
  const includeRevoked = ref(true)
  const loading = ref(false)
  const creating = ref(false)
  const revokingId = ref<string | null>(null)
  const loadError = ref<string | null>(null)
  const actionError = ref<string | null>(null)

  /**
   * Ephemeral in-memory buffer for the newly minted plaintext `dsk_...` secret.
   * Never persisted to localStorage/sessionStorage and cleared as soon as the
   * creation dialog closes.
   */
  const newlyCreatedToken = ref<string | null>(null)
  const newlyCreatedKey = ref<ApiKeyMetadata | null>(null)

  const activeCount = computed(
    () => keys.value.filter((key) => getApiKeyStatus(key) === 'active').length,
  )

  async function load(options?: { includeRevoked?: boolean }): Promise<ApiKeyMetadata[]> {
    if (options?.includeRevoked !== undefined) {
      includeRevoked.value = options.includeRevoked
    }
    loading.value = true
    loadError.value = null
    try {
      const list = await api.listApiKeys(includeRevoked.value)
      keys.value = Array.isArray(list) ? list : []
      return keys.value
    } catch (e) {
      loadError.value = toErrorMessage(e, 'Failed to load API keys')
      return keys.value
    } finally {
      loading.value = false
    }
  }

  async function setIncludeRevoked(next: boolean): Promise<ApiKeyMetadata[]> {
    includeRevoked.value = next
    return load()
  }

  async function create(payload: ApiKeyCreateInput): Promise<ApiKeyCreateResponse> {
    creating.value = true
    actionError.value = null
    try {
      const created = await api.createApiKey(payload)
      const { token, ...metadata } = created
      keys.value = [metadata, ...keys.value.filter((item) => item.id !== metadata.id)]
      newlyCreatedToken.value = token
      newlyCreatedKey.value = metadata
      return created
    } catch (e) {
      actionError.value = toErrorMessage(e, 'Failed to create API key')
      throw e
    } finally {
      creating.value = false
    }
  }

  function clearNewlyCreatedToken(): void {
    newlyCreatedToken.value = null
    newlyCreatedKey.value = null
  }

  async function revoke(tokenId: string): Promise<ApiKeyMetadata> {
    revokingId.value = tokenId
    actionError.value = null
    try {
      const revoked = await api.revokeApiKey(tokenId)
      if (includeRevoked.value) {
        const index = keys.value.findIndex((item) => item.id === tokenId)
        if (index >= 0) {
          const next = [...keys.value]
          next[index] = revoked
          keys.value = next
        } else {
          keys.value = [revoked, ...keys.value]
        }
      } else {
        keys.value = keys.value.filter((item) => item.id !== tokenId)
      }
      return revoked
    } catch (e) {
      actionError.value = toErrorMessage(e, 'Failed to revoke API key')
      throw e
    } finally {
      revokingId.value = null
    }
  }

  function reset(): void {
    keys.value = []
    includeRevoked.value = true
    loading.value = false
    creating.value = false
    revokingId.value = null
    loadError.value = null
    actionError.value = null
    clearNewlyCreatedToken()
  }

  return {
    keys,
    includeRevoked,
    loading,
    creating,
    revokingId,
    loadError,
    actionError,
    newlyCreatedToken,
    newlyCreatedKey,
    activeCount,
    load,
    setIncludeRevoked,
    create,
    clearNewlyCreatedToken,
    revoke,
    reset,
  }
})
