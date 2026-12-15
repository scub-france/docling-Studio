/**
 * What the unfolded page of a citation is drawn from: the analysis the turn
 * read, loaded through the features that own it — its pages and their boxes,
 * the pages a human verified, Docling's confidence. Chat reads them; it
 * keeps none of it, and never reaches into the editor's store.
 */
import { computed, ref, watch, type Ref } from 'vue'
import { fetchAnalysis } from '@/features/analysis'
import {
  buildReadElements,
  type SceneConfidence,
  type SceneElement,
  type ScenePageReviews,
} from '@/features/analysis-editor'
import {
  blockTone,
  formatScore,
  matchBlockScores,
  parseConfidence,
  toneOf,
} from '@/features/confidence'
import { usePageReviewStore } from '@/features/page-review'
import { parseAnalysisPages } from '@/shared/analysisPages'
import { appLocale } from '@/shared/appConfig'
import type { Analysis, Page } from '@/shared/types'

const NO_PAGES: ReadonlySet<number> = new Set()

/** Docling's scores as the scene draws them: each page, and the blocks it is unsure of. */
export function buildSceneConfidence(
  analysis: Pick<Analysis, 'confidenceJson'>,
  pages: readonly Page[],
  locale: string,
): SceneConfidence | null {
  const scores = parseConfidence(analysis.confidenceJson)
  if (!scores) return null
  const low = [...matchBlockScores(pages, scores)].flatMap(([key, value]) => {
    const tone = blockTone(value)
    return tone === 'low'
      ? [[key, { value, label: formatScore(value, locale), tone }] as const]
      : []
  })
  return {
    pages: new Map(
      scores.pages.map((page) => [
        page.pageNumber,
        { label: formatScore(page.mean, locale), tone: toneOf(page.grade) },
      ]),
    ),
    blocks: low.length ? new Map(low) : null,
  }
}

/** The analysis `analysisId` names, as a read-only scene takes it. */
export function useCitedPage(analysisId: Ref<string>) {
  const pageReviews = usePageReviewStore()
  const analysis = ref<Analysis | null>(null)
  const loading = ref(false)
  /** The analysis could not be read: deleted, most likely. */
  const failed = ref(false)

  const pages = computed<Page[]>(() => parseAnalysisPages(analysis.value))
  const elements = computed<SceneElement[]>(() => buildReadElements(pages.value))
  const confidence = computed(() =>
    analysis.value ? buildSceneConfidence(analysis.value, pages.value, appLocale.value) : null,
  )
  const reviews = computed<ScenePageReviews | null>(() =>
    pageReviews.available && pageReviews.analysisId === analysisId.value
      ? { statuses: pageReviews.statuses, unsaved: NO_PAGES, busy: pageReviews.busy }
      : null,
  )

  watch(
    analysisId,
    async (id) => {
      analysis.value = null
      failed.value = false
      loading.value = true
      try {
        const loaded = await fetchAnalysis(id)
        if (analysisId.value !== id) return
        analysis.value = loaded
        void pageReviews.load(id)
      } catch {
        if (analysisId.value === id) failed.value = true
      } finally {
        if (analysisId.value === id) loading.value = false
      }
    },
    { immediate: true },
  )

  return { analysis, pages, elements, confidence, reviews, loading, failed }
}
