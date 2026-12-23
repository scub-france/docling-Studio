<template>
  <div class="workspace-page">
    <!-- Loading doc -->
    <div v-if="loadingDoc" class="workspace-state ui-canvas">
      <span class="ui-spinner spinner" />
    </div>

    <!-- Doc not found / no access -->
    <div v-else-if="docNotFound" class="workspace-state ui-canvas">
      <ResourceNotFoundCard kind="document" :no-access="docNoAccess">
        <RequestAccessPanel
          v-if="!authStore.isSingleUser"
          :document-id="props.id"
          @status="(s) => (docNoAccess = s?.access === 'none')"
        />
      </ResourceNotFoundCard>
    </div>

    <!-- Doc error -->
    <div v-else-if="docError" class="workspace-state ui-canvas">
      <div class="ui-empty">
        <p class="workspace-error" role="alert">{{ docError }}</p>
        <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" class="ui-btn">
          <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M19 12H5m0 0 6-6m-6 6 6 6" />
          </svg>
          {{ t('workspace.backToLibrary') }}
        </RouterLink>
      </div>
    </div>

    <template v-else-if="doc">
      <DocWorkspaceHeader :doc="doc" @updated="(updated) => (doc = updated)">
        <template #actions>
          <p
            v-if="launchError"
            class="analyze-error"
            role="alert"
            :title="launchError"
            data-e2e="workspace-analysis-error"
          >
            {{ launchError }}
          </p>
          <DocumentActionsMenu
            :document-id="id"
            :start-disabled="analysisStore.running"
            :can-edit="doc.canEdit"
            :can-delete="doc.canDelete"
            :can-move="canMoveDoc"
            @start="onLaunchAnalysis"
            @imported="onAnalysisImported"
            @delete="onDeleteDocument"
            @move="moveOpen = true"
          />
        </template>
      </DocWorkspaceHeader>
      <MoveToWorkspaceModal
        v-if="moveOpen"
        :docs="[doc]"
        @close="moveOpen = false"
        @moved="onDocMoved"
      />
      <AnalysisProgressBar v-if="runningAnalysis" :analysis="runningAnalysis" />

      <div class="viewer-content" data-e2e="document-viewer">
        <PagePreviewWithOverlay
          v-if="pages.length"
          :document-id="id"
          :pages="pages"
          :current-page="currentPage"
          :hidden-types="NO_HIDDEN_TYPES"
          :show-labels="false"
          @update:current-page="(p) => (currentPage = p)"
        />
        <div v-else-if="pagesFailed" class="viewer-state ui-canvas">
          <p class="ui-empty workspace-error">{{ t('workspace.previewUnavailable') }}</p>
        </div>
        <div v-else class="viewer-state ui-canvas"><span class="ui-spinner spinner" /></div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import type { Document, Page } from '../shared/types'
import { deleteDocument, fetchDocument, fetchDocumentPages } from '../features/document/api'
import { useAnalysisStore } from '../features/analysis/store'
import { useAuthStore } from '../features/auth'
import { RequestAccessPanel } from '../features/access-requests'
import { MoveToWorkspaceModal, useCollaborationStore } from '../features/collaboration'
import { DocumentActionsMenu } from '../features/document'
import { useI18n } from '../shared/i18n'
import { isNotFoundOrAccessError } from '@/shared/api/http'
import { ROUTES } from '../shared/routing/names'
import { ResourceNotFoundCard } from '../shared/ui'
import AnalysisProgressBar from '../features/analysis/ui/AnalysisProgressBar.vue'
import DocWorkspaceHeader from '../features/document/ui/DocWorkspaceHeader.vue'
import PagePreviewWithOverlay from '../features/document/ui/PagePreviewWithOverlay.vue'
import { reactToOutcome } from './DocWorkspacePage.logic'

// #352 — the document shows in the Parse view's viewer, without boxes.
const NO_HIDDEN_TYPES: ReadonlySet<string> = new Set()

const props = defineProps<{ id: string }>()

const { t } = useI18n()
const router = useRouter()
const authStore = useAuthStore()
const collabStore = useCollaborationStore()
const analysisStore = useAnalysisStore()

const doc = ref<Document | null>(null)
const loadingDoc = ref(true)
const docNotFound = ref(false)
const docNoAccess = ref(false)
const docError = ref<string | null>(null)
const currentPage = ref(1)
const launchError = ref<string | null>(null)
const pages = ref<Page[]>([])
const pagesFailed = ref(false)

const canEditDoc = computed(() => doc.value?.canEdit ?? authStore.can('document:write'))
const canDeleteDoc = computed(() => doc.value?.canDelete ?? authStore.can('document:delete'))
// Single-user mode has no Share dialog, so filing into a workspace gets its own action.
const canMoveDoc = computed(
  () =>
    authStore.isSingleUser &&
    collabStore.workspaces.length > 0 &&
    Boolean(doc.value?.canManageAccess) &&
    !doc.value?.isSample,
)
const moveOpen = ref(false)

function onDocMoved(moved: Document[]): void {
  if (moved[0]) doc.value = moved[0]
  void collabStore.loadWorkspaces()
}

async function onLaunchAnalysis(): Promise<void> {
  if (!canEditDoc.value || analysisStore.running) return
  launchError.value = null
  try {
    await analysisStore.run(props.id)
  } catch {
    // Reported through `analysisStore.lastOutcome`, like every other failure.
  }
}

function onAnalysisImported(analysisId: string): void {
  router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: analysisId } })
}

async function onDeleteDocument(): Promise<void> {
  if (!canDeleteDoc.value) return
  if (!window.confirm(`${t('docs.delete')} "${doc.value?.filename ?? props.id}"?`)) return
  await deleteDocument(props.id)
  router.push({ name: ROUTES.DOCS_LIBRARY })
}

// #342 — when the analysis run ends, open the analysis it produced, or say
// why it failed. `reactToOutcome` ignores runs of another document.
watch(
  () => analysisStore.lastOutcome,
  (outcome) => {
    const reaction = reactToOutcome(outcome, props.id)
    if (reaction.kind === 'open') {
      router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: reaction.analysisId } })
    } else if (reaction.kind === 'error') {
      launchError.value = reaction.reason
        ? t('newAnalysis.failedWithReason', { reason: reaction.reason })
        : t('newAnalysis.failed')
    }
  },
)

// #344 — the analysis running on this document, whose progress shows under the header.
const runningAnalysis = computed(() => {
  const analysis = analysisStore.currentAnalysis
  return analysisStore.running && analysis?.documentId === props.id ? analysis : null
})

async function loadDoc(): Promise<void> {
  loadingDoc.value = true
  docNotFound.value = false
  docNoAccess.value = false
  docError.value = null
  doc.value = null
  const requestedId = props.id
  try {
    const fetched = await fetchDocument(requestedId)
    if (requestedId !== props.id) return
    doc.value = fetched
  } catch (e) {
    if (requestedId !== props.id) return
    if (isNotFoundOrAccessError(e)) {
      docNotFound.value = true
    } else {
      docError.value = (e as Error).message || 'Failed to load document'
    }
  } finally {
    if (requestedId === props.id) loadingDoc.value = false
  }
}

// The viewer needs each page's size to lay out its frames before any analysis.
async function loadPages(): Promise<void> {
  pages.value = []
  pagesFailed.value = false
  const requestedId = props.id
  try {
    const fetched = await fetchDocumentPages(requestedId)
    if (requestedId !== props.id) return
    pages.value = fetched
    pagesFailed.value = fetched.length === 0
  } catch {
    if (requestedId === props.id) pagesFailed.value = true
  }
}

onMounted(async () => {
  await Promise.all([
    loadDoc(),
    loadPages(),
    collabStore.workspacesLoaded ? Promise.resolve() : collabStore.loadWorkspaces(),
  ])
})

watch(
  () => props.id,
  (newId, oldId) => {
    if (newId !== oldId) loadDoc()
    if (newId !== oldId) loadPages()
    if (newId !== oldId) currentPage.value = 1
    if (newId !== oldId) launchError.value = null
  },
)
</script>

<style scoped>
.workspace-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

/* Loading and error sit on the same stage as the document, so nothing jumps
   when the pages arrive. */
.workspace-state,
.viewer-state {
  display: flex;
  flex: 1;
  min-height: 0;
  align-items: center;
  justify-content: center;
}

.workspace-error {
  color: var(--error);
  font-size: 13px;
}

.viewer-content {
  display: flex;
  flex: 1;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
}

.analyze-error {
  max-width: 360px;
  margin: 0;
  overflow: hidden;
  color: var(--error);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.spinner {
  font-size: 26px;
}
</style>
