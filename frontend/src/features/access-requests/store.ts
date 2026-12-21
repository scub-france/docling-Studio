import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import * as api from './api'
import type { AccessRequest, AccessRequestRole } from './types'

/**
 * In-app inbox for "Request access": pending requests the caller may decide
 * (document owner, org admin) and the caller's own requests with their status.
 */
export const useAccessRequestStore = defineStore('accessRequests', () => {
  const inbox = ref<AccessRequest[]>([])
  const mine = ref<AccessRequest[]>([])
  const loading = ref(false)
  const deciding = ref<Record<string, boolean>>({})
  const error = ref<string | null>(null)

  const pendingCount = computed(() => inbox.value.length)

  /** Refresh both lists. Degrades to empty lists when the endpoints are unavailable. */
  async function refresh(): Promise<void> {
    loading.value = true
    try {
      const [inboxList, mineList] = await Promise.all([
        api.fetchAccessRequestInbox().catch(() => [] as AccessRequest[]),
        api.fetchMyAccessRequests().catch(() => [] as AccessRequest[]),
      ])
      inbox.value = Array.isArray(inboxList) ? inboxList : []
      mine.value = Array.isArray(mineList) ? mineList : []
    } finally {
      loading.value = false
    }
  }

  async function decide(
    requestId: string,
    decision:
      | { approve: true; role: AccessRequestRole; expiresAt?: string | null }
      | { approve: false },
  ): Promise<AccessRequest | null> {
    deciding.value = { ...deciding.value, [requestId]: true }
    error.value = null
    try {
      const updated = decision.approve
        ? await api.approveAccessRequest(requestId, decision.role, decision.expiresAt)
        : await api.denyAccessRequest(requestId)
      inbox.value = inbox.value.filter((r) => r.id !== requestId)
      return updated
    } catch (e) {
      error.value = (e as Error).message || 'Failed'
      return null
    } finally {
      const next = { ...deciding.value }
      delete next[requestId]
      deciding.value = next
    }
  }

  function approve(
    requestId: string,
    role: AccessRequestRole,
    expiresAt?: string | null,
  ): Promise<AccessRequest | null> {
    return decide(requestId, { approve: true, role, expiresAt })
  }

  function deny(requestId: string): Promise<AccessRequest | null> {
    return decide(requestId, { approve: false })
  }

  function rememberMine(request: AccessRequest): void {
    mine.value = [request, ...mine.value.filter((r) => r.id !== request.id)]
  }

  function reset(): void {
    inbox.value = []
    mine.value = []
    deciding.value = {}
    error.value = null
    loading.value = false
  }

  return {
    inbox,
    mine,
    loading,
    deciding,
    error,
    pendingCount,
    refresh,
    approve,
    deny,
    rememberMine,
    reset,
  }
})
