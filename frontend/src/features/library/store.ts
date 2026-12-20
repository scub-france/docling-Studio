import { acceptHMRUpdate, defineStore } from 'pinia'
import { ref } from 'vue'

import { deleteAnalysis, fetchDocumentAnalysisSummaries } from '@/features/analysis'
import type { AnalysisSummary, DocumentAnalysisOverview } from '@/shared/types'
import * as api from './api'

/** How often the overview is read again while an analysis runs. */
export const FOLLOW_INTERVAL = 3000

export function isRunning(analysis: Pick<AnalysisSummary, 'status'> | null | undefined): boolean {
  return analysis?.status === 'PENDING' || analysis?.status === 'RUNNING'
}

/**
 * The analyses of the documents in the library (#460).
 *
 * Two levels of detail: the overview, one light entry per document, read for
 * the whole list and followed while an analysis runs; and the versions of one
 * document, every analysis it has, read when its row is unfolded.
 */
export const useLibraryStore = defineStore('library', () => {
  const overview = ref<ReadonlyMap<string, DocumentAnalysisOverview>>(new Map())
  /** The analyses of each unfolded document, newest first. */
  const versions = ref<ReadonlyMap<string, AnalysisSummary[]>>(new Map())
  /** Documents whose versions could not be read. */
  const versionsFailed = ref<ReadonlySet<string>>(new Set())
  const failed = ref(false)
  let following: ReturnType<typeof setInterval> | null = null

  async function load(): Promise<void> {
    try {
      const entries = await api.fetchAnalysisOverview()
      overview.value = new Map(entries.map((entry) => [entry.documentId, entry]))
      failed.value = false
    } catch (error) {
      failed.value = true
      console.error('Failed to load the analyses of the documents', error)
    }
  }

  function hasRunning(): boolean {
    return [...overview.value.values()].some((entry) => isRunning(entry.latestAnalysis))
  }

  /**
   * Read the overview again every few seconds while an analysis runs, and
   * stop once none does. A run that ends changes the versions of its
   * document: those already unfolded are read again.
   */
  function follow(): void {
    if (following || !hasRunning()) return
    following = setInterval(async () => {
      const before = new Map(
        [...overview.value].map(([id, entry]) => [id, entry.latestAnalysis?.status]),
      )
      await load()
      for (const [id, entry] of overview.value) {
        if (versions.value.has(id) && before.get(id) !== entry.latestAnalysis?.status)
          void loadVersions(id)
      }
      if (!hasRunning()) stopFollowing()
    }, FOLLOW_INTERVAL)
  }

  function stopFollowing(): void {
    if (following) clearInterval(following)
    following = null
  }

  async function loadVersions(documentId: string): Promise<void> {
    try {
      const summaries = await fetchDocumentAnalysisSummaries(documentId)
      versions.value = new Map(versions.value).set(documentId, summaries)
      versionsFailed.value = new Set([...versionsFailed.value].filter((id) => id !== documentId))
    } catch (error) {
      versionsFailed.value = new Set([...versionsFailed.value, documentId])
      console.error('Failed to load the analyses of a document', error)
    }
  }

  function forgetVersions(documentId: string): void {
    const next = new Map(versions.value)
    next.delete(documentId)
    versions.value = next
  }

  /** Make an analysis the one its document opens on. */
  async function makeCurrent(documentId: string, analysisId: string): Promise<void> {
    await api.selectCurrentAnalysis(documentId, analysisId)
    await load()
  }

  /** Delete one analysis of a document; the server picks the next current one. */
  async function removeVersion(documentId: string, analysisId: string): Promise<void> {
    await deleteAnalysis(analysisId)
    await Promise.all([load(), loadVersions(documentId)])
  }

  function reset(): void {
    stopFollowing()
    overview.value = new Map()
    versions.value = new Map()
    versionsFailed.value = new Set()
    failed.value = false
  }

  return {
    overview,
    versions,
    versionsFailed,
    failed,
    load,
    follow,
    stopFollowing,
    loadVersions,
    forgetVersions,
    makeCurrent,
    removeVersion,
    reset,
  }
})

if (import.meta.hot) import.meta.hot.accept(acceptHMRUpdate(useLibraryStore, import.meta.hot))
