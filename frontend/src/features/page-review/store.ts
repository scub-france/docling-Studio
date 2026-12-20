import { acceptHMRUpdate, defineStore } from 'pinia'
import { computed, ref } from 'vue'

import type { PageReviewState, PageReviewStatus } from '@/shared/types'
import * as api from './api'

/**
 * The verified pages of the analysis on screen (#459).
 *
 * One analysis at a time: the analysis page loads it, the scene shows each
 * page's state and the header counts. A page is `verified`, or `modified`
 * when a saved edit changed it after it was verified; a page with no mark is
 * simply absent.
 */
export const usePageReviewStore = defineStore('page-review', () => {
  const analysisId = ref<string | null>(null)
  const pageCount = ref(0)
  const statuses = ref<ReadonlyMap<number, PageReviewStatus>>(new Map())
  /** Attribution of each verified page by page number, when provided by the backend. */
  const verifiedBy = ref<
    ReadonlyMap<number, { verifiedByUserId: string | null; verifiedByName: string | null }>
  >(new Map())
  /** Pages whose mark is being written. */
  const busy = ref<ReadonlySet<number>>(new Set())
  /** The last request failed: the marks on screen may be out of date. */
  const failed = ref(false)

  const verifiedCount = computed(
    () => [...statuses.value.values()].filter((status) => status === 'verified').length,
  )
  /** The analysis has pages to verify, and their marks are known. */
  const available = computed(() => analysisId.value !== null && pageCount.value > 0)
  const complete = computed(() => available.value && verifiedCount.value === pageCount.value)

  function apply(state: PageReviewState): void {
    // An answer for an analysis the viewer already left.
    if (state.analysisId !== analysisId.value) return
    pageCount.value = state.pageCount
    statuses.value = new Map(
      state.pages.map((page) => [page.pageNumber, page.modifiedSince ? 'modified' : 'verified']),
    )
    verifiedBy.value = new Map(
      state.pages.map((page) => [
        page.pageNumber,
        {
          verifiedByUserId: page.verifiedByUserId ?? null,
          verifiedByName: page.verifiedByName ?? null,
        },
      ]),
    )
    failed.value = false
  }

  /** Read the marks of `id`. Called again after a save, it brings them up to date. */
  async function load(id: string): Promise<void> {
    if (analysisId.value !== id) reset()
    analysisId.value = id
    try {
      apply(await api.fetchPageReviews(id))
    } catch (error) {
      if (analysisId.value !== id) return
      failed.value = true
      console.error('Failed to load the verified pages', error)
    }
  }

  /** Verify a page that is not, or was changed since; unverify one that is. */
  async function toggle(pageNumber: number): Promise<void> {
    const id = analysisId.value
    if (!id || busy.value.has(pageNumber)) return
    const verified = statuses.value.get(pageNumber) === 'verified'
    busy.value = new Set([...busy.value, pageNumber])
    try {
      apply(await (verified ? api.unverifyPage(id, pageNumber) : api.verifyPage(id, pageNumber)))
    } catch (error) {
      if (analysisId.value === id) failed.value = true
      console.error('Failed to update the verified page', error)
    } finally {
      busy.value = new Set([...busy.value].filter((page) => page !== pageNumber))
    }
  }

  function reset(): void {
    analysisId.value = null
    pageCount.value = 0
    statuses.value = new Map()
    verifiedBy.value = new Map()
    busy.value = new Set()
    failed.value = false
  }

  return {
    analysisId,
    pageCount,
    statuses,
    verifiedBy,
    busy,
    failed,
    verifiedCount,
    available,
    complete,
    load,
    toggle,
    reset,
  }
})

if (import.meta.hot) import.meta.hot.accept(acceptHMRUpdate(usePageReviewStore, import.meta.hot))
