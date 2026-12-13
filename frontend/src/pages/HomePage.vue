<template>
  <HomeLegacyPage v-if="!flags.ragPipelineEnabled" />
  <div
    v-else
    class="home-page"
    :class="{ 'home-page--stacks': docStore.documents.length }"
    data-e2e="home-page"
  >
    <!-- The library, as stacks of pages on a table (#472). -->
    <HomeStacks
      v-if="docStore.documents.length"
      :documents="docStore.documents"
      :overview="library.overview"
    />
    <!-- Nothing imported yet: the way in, and the sample document. -->
    <div v-else-if="docStore.loaded" class="home-inner">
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
          </div>
          <p v-if="sampleFailed" class="hero-error" role="alert">{{ t('sample.failed') }}</p>
        </div>
        <HomeScene class="hero-scene" />
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { fetchSampleDocument, openSampleDocument } from '../features/document/api'
import { useSampleOffer } from '../features/document/sampleOffer'
import { useDocumentStore } from '../features/document/store'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useLibraryStore } from '../features/library'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import type { SampleDocument } from '../shared/types'
import HomeLegacyPage from './HomeLegacyPage.vue'
import HomeScene from './HomeScene.vue'
import HomeStacks from './HomeStacks.vue'

// An install with the docs surface off keeps the page it had (HomeLegacyPage).
// Keep comments out of the template's root: in development Vue keeps them, the
// root turns into a fragment, and the page transition of App.vue never ends
// (the next page stays blank until a reload).
const flags = useFeatureFlagStore()
const docStore = useDocumentStore()
const library = useLibraryStore()
const sampleOffer = useSampleOffer()
const router = useRouter()
const { t } = useI18n()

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

async function loadSample(): Promise<void> {
  if (!flags.isEnabled('sampleDocument')) return
  try {
    sample.value = await fetchSampleDocument()
  } catch (error) {
    console.error('Failed to load the sample document', error)
  }
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------
onMounted(() => {
  if (!flags.ragPipelineEnabled) return
  void docStore.load()
  // An analysis left running is followed to its end, as in the library.
  void library.load().then(() => library.follow())
  void loadSample()
})
onBeforeUnmount(() => library.stopFollowing())
</script>

<style scoped>
/* The dotted ground of the scene, as behind a page being read. */
.home-page {
  height: 100%;
  overflow: auto;
  background-image: radial-gradient(var(--canvas-dot) 1px, transparent 1px);
  background-size: 22px 22px;
}
/* The table fills the page and scrolls nothing: the camera moves instead. */
.home-page--stacks {
  overflow: clip;
  background-image: none;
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
  .hero-copy {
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
