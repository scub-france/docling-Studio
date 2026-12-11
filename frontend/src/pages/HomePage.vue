<template>
  <!-- An install with the docs surface off keeps the page it had. -->
  <HomeLegacyPage v-if="!flags.ragPipelineEnabled" />
  <div v-else class="home-page" data-e2e="home-page">
    <div class="home-inner">
      <section class="hero">
        <div class="hero-copy">
          <div class="ui-eyebrow">{{ t('nav.home') }}</div>
          <h1 class="hero-title">{{ t('home.headline') }}</h1>
          <p class="hero-lead">{{ t('home.lead') }}</p>
          <div class="hero-actions">
            <RouterLink
              :to="{ name: ROUTES.DOCS_NEW }"
              class="ui-btn ui-btn--primary hero-btn"
              data-e2e="home-import"
            >
              <svg class="btn-icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 5v14M5 12h14" />
              </svg>
              {{ t('home.import') }}
            </RouterLink>
            <button
              v-if="sampleOffer.offered.value"
              type="button"
              class="ui-btn hero-btn"
              :disabled="openingSample"
              data-e2e="home-sample"
              @click="openSample"
            >
              {{ openingSample ? t('sample.opening') : t('sample.open') }}
              <span v-if="sample" class="ui-mono hero-facts">
                {{ t('home.sampleFacts', { pages: sample.pageCount, tables: sample.tableCount }) }}
              </span>
            </button>
            <RouterLink
              v-else
              :to="{ name: ROUTES.DOCS_LIBRARY }"
              class="ui-btn hero-btn"
              data-e2e="home-library"
            >
              {{ t('home.library') }}
            </RouterLink>
          </div>
          <p v-if="sampleFailed" class="hero-error" role="alert">{{ t('sample.failed') }}</p>
        </div>
        <HomeScene class="hero-scene" />
      </section>

      <!-- Only once there is something to resume. -->
      <section v-if="recent.length" class="resume" data-e2e="home-resume">
        <div class="resume-head">
          <h2 class="resume-title">{{ t('home.resume') }}</h2>
          <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" class="resume-all">
            {{ t('home.allDocuments') }}
          </RouterLink>
        </div>
        <div class="resume-grid">
          <RouterLink
            v-for="doc in recent"
            :key="doc.id"
            :to="getOpenTarget(doc.id, library.overview.get(doc.id))"
            class="ui-card ui-card--link resume-card"
            data-e2e="home-resume-doc"
            :data-doc-id="doc.id"
          >
            <img class="resume-thumb" :src="getPreviewUrl(doc.id)" alt="" loading="lazy" />
            <span class="resume-body">
              <span class="resume-name" :title="doc.filename">{{ doc.filename }}</span>
              <span class="resume-meta">
                <AnalysisStatusChip
                  v-if="library.overview.get(doc.id)?.latestAnalysis"
                  :analysis="library.overview.get(doc.id)!.latestAnalysis!"
                  hook="home-resume-status"
                />
                <span class="ui-mono resume-when">{{ formatWhen(doc) }}</span>
              </span>
              <span v-if="verifiedOf(doc)" class="resume-verified">
                <span
                  class="ui-progress resume-bar"
                  :class="{ 'resume-bar--complete': verifiedOf(doc)!.complete }"
                  :style="{ '--value': verifiedOf(doc)!.percent }"
                  aria-hidden="true"
                />
                <span class="ui-mono"
                  >{{ verifiedOf(doc)!.verified }} / {{ verifiedOf(doc)!.total }}</span
                >
              </span>
            </span>
          </RouterLink>
        </div>
      </section>

      <section class="verbs">
        <div class="ui-card verb">
          <h2 class="verb-word">{{ t('home.check') }}</h2>
          <p class="verb-line">{{ t('home.checkLine') }}</p>
          <div class="verb-pages" aria-hidden="true">
            <span class="verb-page verb-page--done" />
            <span class="verb-page verb-page--done" />
            <span class="verb-page verb-page--done" />
            <span class="verb-page" />
            <span class="verb-page" />
          </div>
        </div>
        <div class="ui-card verb">
          <h2 class="verb-word">{{ t('home.correct') }}</h2>
          <p class="verb-line">{{ t('home.correctLine') }}</p>
          <div class="ui-mono verb-edit" aria-hidden="true">
            <span class="verb-edit-old">2,7</span>
            <span class="verb-edit-new">2,1</span>
          </div>
        </div>
        <div class="verb verb--dark">
          <h2 class="verb-word">{{ t('home.connect') }}</h2>
          <p class="verb-line">{{ t('home.connectLine') }}</p>
          <div v-if="mcpUrl" class="mcp" data-e2e="home-mcp">
            <span class="mcp-dot" aria-hidden="true" />
            <code class="mcp-url">{{ mcpUrl }}</code>
            <button type="button" class="mcp-copy" data-e2e="home-mcp-copy" @click="copyMcpUrl">
              {{ copied ? t('home.copied') : t('home.copy') }}
            </button>
          </div>
          <RouterLink v-else :to="{ name: ROUTES.SETTINGS }" class="mcp-settings">
            {{ t('home.connectSettings') }}
          </RouterLink>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { fetchSampleDocument, getPreviewUrl, openSampleDocument } from '../features/document/api'
import { useSampleOffer } from '../features/document/sampleOffer'
import { useDocumentStore } from '../features/document/store'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import {
  AnalysisStatusChip,
  getOpenTarget,
  getVerifiedProgress,
  useLibraryStore,
  type VerifiedProgress,
} from '../features/library'
import { getMcpServer } from '../features/mcp-config/api'
import { buildMcpClientUrl } from '../features/mcp-config/client'
import { appLocale } from '../shared/appConfig'
import { formatRelativeTime } from '../shared/format'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import type { Document, SampleDocument } from '../shared/types'
import HomeLegacyPage from './HomeLegacyPage.vue'
import HomeScene from './HomeScene.vue'

const RECENT_COUNT = 3
const COPIED_MS = 1600

const flags = useFeatureFlagStore()
const docStore = useDocumentStore()
const library = useLibraryStore()
const sampleOffer = useSampleOffer()
const router = useRouter()
const { t } = useI18n()

const recent = computed(() => docStore.documents.slice(0, RECENT_COUNT))

function verifiedOf(doc: Document): VerifiedProgress | null {
  return getVerifiedProgress(doc.pageCount, library.overview.get(doc.id))
}

function formatWhen(doc: Document): string {
  return formatRelativeTime(doc.createdAt, appLocale.value)
}

// ---------------------------------------------------------------------------
// The sample document (#458), while the library is empty
// ---------------------------------------------------------------------------
const sample = ref<SampleDocument | null>(null)
const openingSample = ref(false)
const sampleFailed = ref(false)

async function openSample(): Promise<void> {
  openingSample.value = true
  sampleFailed.value = false
  try {
    const opened = await openSampleDocument()
    await router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: opened.analysisId } })
  } catch (error) {
    console.error('Failed to open the sample document', error)
    sampleFailed.value = true
  } finally {
    openingSample.value = false
  }
}

// ---------------------------------------------------------------------------
// The MCP server, when it is mounted
// ---------------------------------------------------------------------------
const mcpUrl = ref('')
const copied = ref(false)
let copiedTimer: ReturnType<typeof setTimeout> | null = null

async function copyMcpUrl(): Promise<void> {
  try {
    await navigator.clipboard.writeText(mcpUrl.value)
  } catch (error) {
    console.error('Failed to copy the MCP address', error)
    return
  }
  copied.value = true
  if (copiedTimer) clearTimeout(copiedTimer)
  copiedTimer = setTimeout(() => (copied.value = false), COPIED_MS)
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------
async function loadSample(): Promise<void> {
  if (!flags.isEnabled('sampleDocument')) return
  try {
    sample.value = await fetchSampleDocument()
  } catch (error) {
    console.error('Failed to load the sample document', error)
  }
}

async function loadMcp(): Promise<void> {
  try {
    const server = await getMcpServer()
    if (server.enabled) mcpUrl.value = buildMcpClientUrl(window.location.origin, server.path)
  } catch (error) {
    console.error('Failed to read the MCP server', error)
  }
}

onMounted(() => {
  if (!flags.ragPipelineEnabled) return
  void docStore.load()
  // An analysis left running is followed to its end, as in the library.
  void library.load().then(() => library.follow())
  void loadSample()
  void loadMcp()
})
onBeforeUnmount(() => {
  library.stopFollowing()
  if (copiedTimer) clearTimeout(copiedTimer)
})
</script>

<style scoped>
/* The dotted ground of the scene, as behind a page being read. */
.home-page {
  height: 100%;
  overflow: auto;
  background-image: radial-gradient(var(--canvas-dot) 1px, transparent 1px);
  background-size: 22px 22px;
}

.home-inner {
  display: flex;
  max-width: 1120px;
  flex-direction: column;
  gap: 56px;
  margin: 0 auto;
  padding: 40px 48px 64px;
}

.hero {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 24px;
}
.hero-copy {
  display: flex;
  min-width: 0;
  flex: 1 1 420px;
  flex-direction: column;
  gap: 22px;
  animation: rise 600ms var(--ease-out) both;
}
.hero-scene {
  min-width: 0;
  flex: 1 1 440px;
}
.hero-title {
  margin: 0;
  color: var(--text);
  font-size: clamp(44px, 6vw, 76px);
  font-weight: 800;
  letter-spacing: -0.045em;
  line-height: 0.98;
  text-wrap: balance;
}
.hero-lead {
  max-width: 440px;
  margin: 0;
  color: var(--text-secondary);
  font-size: 18px;
  line-height: 1.5;
}
.hero-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.hero-btn {
  min-height: 48px;
  padding: 0 20px;
  border-radius: 11px;
  font-size: 15px;
}
.hero-facts {
  color: var(--text-muted);
  font-size: 12px;
}
.hero-error {
  margin: 0;
  color: var(--error);
  font-size: 14px;
}
.btn-icon {
  width: 16px;
  height: 16px;
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  stroke-width: 2.2;
}

.resume {
  display: flex;
  flex-direction: column;
  gap: 16px;
  animation: rise 600ms 120ms var(--ease-out) both;
}
.resume-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}
.resume-title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.resume-all {
  color: var(--accent-text);
  font-size: 14px;
  font-weight: 500;
  text-decoration: none;
}
.resume-all:hover {
  text-decoration: underline;
}
.resume-grid,
.verbs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 16px;
}
.resume-card {
  display: flex;
  gap: 16px;
  padding: 16px;
  color: inherit;
  text-decoration: none;
}
.resume-card:hover {
  border-color: var(--accent);
}
.resume-thumb {
  width: 58px;
  height: 76px;
  flex: none;
  border-radius: 3px;
  background: #fffdf8;
  box-shadow: var(--shadow-page);
  object-fit: cover;
  object-position: top;
}
.resume-body {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 8px;
}
.resume-name {
  overflow: hidden;
  font-size: 15px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.resume-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.resume-when {
  color: var(--text-muted);
  font-size: 12px;
}
.resume-verified {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: auto;
  color: var(--text-secondary);
  font-size: 12px;
}
.resume-bar {
  flex: 1;
  height: 6px;
}
.resume-bar--complete::after {
  background: var(--success);
}

.verbs {
  animation: rise 600ms 220ms var(--ease-out) both;
}
.verb {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 24px;
}
.verb-word {
  margin: 0;
  font-size: 32px;
  font-weight: 800;
  letter-spacing: -0.04em;
}
.verb-line {
  margin: 0;
  color: var(--text-secondary);
  font-size: 15px;
  line-height: 1.5;
}
.verb-pages {
  display: flex;
  gap: 5px;
  margin-top: 12px;
}
.verb-page {
  width: 22px;
  height: 28px;
  border: 1.5px dashed var(--text-muted);
  border-radius: 3px;
}
.verb-page--done {
  border: 1.5px solid var(--success);
  background: var(--success-muted);
}
.verb-edit {
  display: flex;
  gap: 8px;
  margin-top: 12px;
  font-size: 14px;
  font-weight: 500;
}
.verb-edit-old {
  color: var(--text-muted);
  text-decoration: line-through;
}
.verb-edit-new {
  padding: 0 6px;
  border-radius: 4px;
  background: var(--accent-muted);
  color: var(--accent-text);
}

/* The one dark card, in both themes: the dock's glass, at rest. */
.verb--dark {
  border-radius: var(--radius-lg);
  background: #18181b;
  box-shadow: var(--shadow-lg);
  color: #fafafa;
}
.verb--dark .verb-line {
  color: #a1a1aa;
}
.mcp {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding: 4px 4px 4px 12px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: var(--radius);
  background: rgba(255, 255, 255, 0.06);
}
.mcp-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
  background: #4ade80;
}
.mcp-url {
  overflow: hidden;
  min-width: 0;
  flex: 1;
  font-family: var(--font-mono);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mcp-copy {
  min-height: 36px;
  padding: 0 12px;
  border: 0;
  border-radius: var(--radius-sm);
  background: #fff;
  color: #18181b;
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
}
.mcp-copy:focus-visible,
.mcp-settings:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.mcp-settings {
  margin-top: 12px;
  color: #fb923c;
  font-size: 14px;
  font-weight: 500;
  text-decoration: none;
}

@keyframes rise {
  from {
    opacity: 0;
    transform: translateY(14px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .hero-copy,
  .resume,
  .verbs {
    animation: none;
  }
}

@media (max-width: 720px) {
  .home-inner {
    gap: 40px;
    padding: 24px 20px 48px;
  }
}
</style>
