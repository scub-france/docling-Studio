<template>
  <div class="parse-tab" data-e2e="parse-tab">
    <LayersBar
      v-if="layersOpen"
      id="parse-layers-bar"
      closable
      :elements="allPageElements"
      :hidden-types="hiddenTypes"
      @update:hidden-types="(next) => (hiddenTypes = next)"
      @close="layersOpen = false"
    >
      <template #action>
        <button
          type="button"
          class="show-all-btn"
          :disabled="!documentStore.focusedRef"
          :title="t('parse.showAllHint')"
          data-e2e="parse-show-all"
          @click="onShowAll"
        >
          {{ t('parse.showAll') }}
        </button>
      </template>
    </LayersBar>
    <div class="parse-body" :class="{ 'properties-open': propertiesOpen }">
      <aside
        class="parse-structure"
        :class="{ 'parse-drawer--closed': !structureOpen }"
        data-e2e="parse-structure"
      >
        <header class="parse-structure-header">
          <h2 v-if="structureOpen" class="parse-structure-title">
            {{ t('parse.structureTitle') }}
          </h2>
          <button
            type="button"
            class="drawer-toggle"
            :aria-expanded="structureOpen"
            :aria-label="t('parse.structureTitle')"
            :title="t('parse.structureTitle')"
            data-e2e="structure-drawer-toggle"
            @click="structureOpen = !structureOpen"
          >
            {{ structureOpen ? '‹' : '›' }}
          </button>
          <span v-if="structureOpen" class="parse-structure-count">
            {{ t('parse.structureNodes', { n: nodeCount }) }}
          </span>
          <div v-if="structureOpen" class="parse-structure-actions">
            <button
              type="button"
              class="tree-action-btn"
              :title="treeDefaultOpen ? t('parse.collapseAll') : t('parse.expandAll')"
              :aria-label="treeDefaultOpen ? t('parse.collapseAll') : t('parse.expandAll')"
              data-e2e="tree-toggle-all"
              @click="treeDefaultOpen ? onCollapseAll() : onExpandAll()"
            >
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <path d="M3 4h14M6 10h8M8 16h4" />
              </svg>
            </button>
          </div>
        </header>
        <button
          v-if="!structureOpen"
          type="button"
          class="collapsed-rail-label"
          tabindex="-1"
          aria-hidden="true"
          @click="structureOpen = true"
        >
          {{ t('parse.structureTitle') }}
        </button>
        <input
          v-if="structureOpen"
          v-model="filter"
          type="text"
          class="parse-structure-filter"
          :placeholder="t('parse.filterPlaceholder')"
          data-e2e="structure-filter"
        />
        <DocTreeRail
          v-if="structureOpen"
          :key="treeRemountKey"
          :nodes="filteredNodes"
          :loading="treeLoading"
          :error="treeError"
          :selected="documentStore.focusedRef"
          :highlight="documentStore.focusedRef"
          :default-open="treeDefaultOpen"
          :revealed-refs="revealedRefs"
          :focused-ref="documentStore.focusedRef"
          :reveal-tick="documentStore.focusTick"
          @select="onTreeSelect"
          @reload="loadTree"
        />
      </aside>
      <div class="parse-stage">
        <div v-if="!documentStore.workspacePages.length" class="parse-stage-tools">
          <button
            type="button"
            class="layers-open-btn"
            :class="{ active: layersOpen || hiddenTypes.size > 0 }"
            :aria-expanded="layersOpen"
            aria-controls="parse-layers-bar"
            :title="t('layers.toggleBarHint')"
            data-e2e="layers-bar-toggle"
            @click="layersOpen = !layersOpen"
          >
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <path d="M10 3 2.5 7 10 11l7.5-4L10 3Z" />
              <path d="M2.5 10.5 10 14.5l7.5-4" />
              <path d="M2.5 14 10 18l7.5-4" />
            </svg>
            <span>{{ t('layers.toggleBar') }}</span>
            <span v-if="hiddenTypes.size > 0" class="layers-open-badge">{{
              hiddenTypes.size
            }}</span>
          </button>
        </div>
        <div class="parse-preview">
          <PagePreviewWithOverlay
            v-if="documentStore.workspacePages.length"
            :document-id="docId"
            :pages="documentStore.workspacePages"
            :current-page="currentPage"
            :hidden-types="hiddenTypes"
            :show-labels="true"
            :highlighted-refs="highlightedRefs"
            :focus-tick="documentStore.focusTick"
            @update:current-page="(p) => (currentPage = p)"
            @hover-element="onHoverElement"
            @click-element="onClickElement"
          >
            <template #actions>
              <button
                type="button"
                class="layers-open-btn"
                :class="{ active: layersOpen || hiddenTypes.size > 0 }"
                :aria-expanded="layersOpen"
                aria-controls="parse-layers-bar"
                :title="t('layers.toggleBarHint')"
                data-e2e="layers-bar-toggle"
                @click="layersOpen = !layersOpen"
              >
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <path d="M10 3 2.5 7 10 11l7.5-4L10 3Z" />
                  <path d="M2.5 10.5 10 14.5l7.5-4" />
                  <path d="M2.5 14 10 18l7.5-4" />
                </svg>
                <span>{{ t('layers.toggleBar') }}</span>
                <span v-if="hiddenTypes.size > 0" class="layers-open-badge">{{
                  hiddenTypes.size
                }}</span>
              </button>
            </template>
          </PagePreviewWithOverlay>
          <div v-else class="parse-state parse-state--empty">
            <p>{{ t('parse.noAnalysis') }}</p>
          </div>
        </div>
        <TraceTimeline
          v-if="reasoningAvailable && rightTab === 'ask'"
          class="parse-trace-dock"
          :trace="reasoningStore.activeTrace"
          :running="reasoningStore.running"
          :selected-step-id="reasoningStore.selectedStepId"
          :doc-loaded="docLoaded"
          @select-step="reasoningStore.selectStep"
        />
      </div>
      <aside
        class="properties-drawer"
        :class="{ 'properties-drawer--closed': !propertiesOpen }"
        data-e2e="properties-drawer"
      >
        <button
          type="button"
          class="drawer-toggle properties-toggle"
          :aria-expanded="propertiesOpen"
          :aria-label="t('parse.propertiesTitle')"
          :title="t('parse.propertiesTitle')"
          data-e2e="properties-drawer-toggle"
          @click="propertiesOpen = !propertiesOpen"
        >
          {{ propertiesOpen ? '›' : '‹' }}
        </button>
        <button
          v-if="!propertiesOpen"
          type="button"
          class="collapsed-rail-label"
          tabindex="-1"
          aria-hidden="true"
          @click="propertiesOpen = true"
        >
          {{ t('parse.propertiesTitle') }}
        </button>
        <div v-if="propertiesOpen && reasoningAvailable" class="parse-tabs">
          <button
            type="button"
            class="parse-tab-btn"
            :class="{ active: rightTab === 'props' }"
            data-e2e="props-tab"
            @click="rightTab = 'props'"
          >
            {{ t('props.tab') }}
          </button>
          <button
            type="button"
            class="parse-tab-btn"
            :class="{ active: rightTab === 'ask' }"
            data-e2e="ask-tab"
            @click="rightTab = 'ask'"
          >
            {{ t('ask.tab') }}
            <span v-if="reasoningStore.turns.length" class="parse-tab-pill">{{
              reasoningStore.turns.length
            }}</span>
          </button>
        </div>
        <ConversationPanel
          v-if="propertiesOpen && reasoningAvailable && rightTab === 'ask'"
          :turns="reasoningStore.turns"
          :selected-turn-id="reasoningStore.selectedTurnId"
          :doc-loaded="docLoaded"
          :running="reasoningStore.running"
          @select-turn="reasoningStore.selectTurn"
          @run="onRunReasoning"
        />
        <ElementProperties
          v-else-if="propertiesOpen"
          :element="selectedElementData?.element ?? null"
          :page-width="selectedElementPage?.width ?? 0"
          :page-height="selectedElementPage?.height ?? 0"
          :page-number="selectedElementData?.pageNumber ?? currentPage"
          :linked-chunk="linkedChunk"
        />
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * Parse view (#264). Shows the Docling extraction graph for a document:
 *
 *   - LAYERS bar (chip filters per element type + Show labels toggle)
 *   - Structure tree (left rail — element hierarchy per page)
 *   - Page preview with bbox overlay (center)
 *
 * Two-way link between tree and overlay:
 *   - Selecting a node in the tree → highlight its bbox on the preview
 *   - Clicking a bbox → select the matching node in the tree
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import type { Analysis, Chunk, DocChunk, DocTreeNode, PageElement } from '../shared/types'
import { fetchDocumentTree } from '../features/document/api'
import { useDocumentStore } from '../features/document/store'
import { findChunkForElement } from '../features/document/linkedView'
import { collectAncestorRefs } from '../features/document/treeReveal'
import DocTreeRail from '../features/document/ui/DocTreeRail.vue'
import ElementProperties from '../features/document/ui/ElementProperties.vue'
import LayersBar from '../features/document/ui/LayersBar.vue'
import PagePreviewWithOverlay from '../features/document/ui/PagePreviewWithOverlay.vue'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useReasoningStore } from '../features/reasoning/store'
import ConversationPanel from '../features/reasoning/ui/ConversationPanel.vue'
import TraceTimeline from '../features/reasoning/ui/TraceTimeline.vue'
import { useI18n } from '../shared/i18n'

const props = defineProps<{
  docId: string
  /** The saved analysis to show read-only, already loaded by the host page. */
  analysis: Analysis
  /** From a deep link: the element to focus, the page to open. */
  focusRef?: string
  page?: number
}>()

const { t } = useI18n()
const documentStore = useDocumentStore()
const reasoningStore = useReasoningStore()
const featureFlags = useFeatureFlagStore()

// Reasoning is backend-gated (REASONING_ENABLED + docling-agent importable),
// and ASK_MODE hides it unless set to visible. When off, the Parse view is
// pixel-identical to before: no Ask tab, no dock.
const reasoningAvailable = computed(() => featureFlags.isEnabled('reasoning'))
// Right panel defaults to Properties; Ask is opt-in (#303 design decision).
const rightTab = ref<'props' | 'ask'>('props')
const docLoaded = computed(() => documentStore.workspacePages.length > 0)

function onRunReasoning(query: string, model: string | undefined): void {
  void reasoningStore.run(props.docId, query, model)
}

function extractAnalysisChunks(analysis: Analysis): DocChunk[] {
  if (!analysis.chunksJson) return []
  try {
    return (JSON.parse(analysis.chunksJson) as Chunk[]).map((chunk, sequence) => ({
      id: `analysis-${analysis.id}-${sequence}`,
      docId: analysis.documentId,
      sequence,
      text: chunk.text,
      headings: chunk.headings,
      sourcePage: chunk.sourcePage,
      tokenCount: chunk.tokenCount,
      bboxes: chunk.bboxes,
      docItems: [],
      createdAt: analysis.createdAt,
      updatedAt: analysis.createdAt,
    }))
  } catch {
    return []
  }
}

const currentPage = ref(1)
const structureOpen = ref(false)
const propertiesOpen = ref(false)
const layersOpen = ref(false)
const hiddenTypes = ref<Set<string>>(new Set())

// Expand/Collapse all — bumping `treeRemountKey` re-keys the rail so every
// DocTreeNode mounts fresh and picks up the new `treeDefaultOpen` value.
const treeRemountKey = ref(0)
const treeDefaultOpen = ref<boolean | null>(null)
function onExpandAll(): void {
  treeDefaultOpen.value = true
  treeRemountKey.value++
}
function onCollapseAll(): void {
  treeDefaultOpen.value = false
  treeRemountKey.value++
}

const tree = ref<DocTreeNode[]>([])
const treeLoading = ref(false)
const treeError = ref<string | null>(null)
const filter = ref('')

const allPageElements = computed<PageElement[]>(() =>
  documentStore.workspacePages.flatMap((page) => page.elements),
)

const selectedElementData = computed<{ element: PageElement; pageNumber: number } | null>(() => {
  // `focusedRef` is the single source of truth for selection (#303); the
  // page number comes along so the panel can render an element that lives
  // on a page other than the one currently shown (#309 cross-page preview).
  const ref = documentStore.focusedRef
  if (!ref) return null
  // Search every page — the focused ref may point to an element on a
  // different page than the one currently rendered (the click also
  // triggers a page change, but until that lands the panel still wants
  // to show the element's data).
  for (const page of documentStore.workspacePages) {
    const el = page.elements.find((e) => e.self_ref === ref)
    if (el) return { element: el, pageNumber: page.page_number }
  }
  return null
})

const selectedElementPage = computed(() => {
  if (!selectedElementData.value) return null
  return (
    documentStore.workspacePages.find(
      (page) => page.page_number === selectedElementData.value?.pageNumber,
    ) ?? null
  )
})

const linkedChunk = computed<DocChunk | null>(() => {
  if (!selectedElementData.value) return null
  return findChunkForElement(
    selectedElementData.value.element,
    selectedElementData.value.pageNumber,
    activeChunks.value,
  )
})

const activeChunks = computed<DocChunk[]>(() => extractAnalysisChunks(props.analysis))

const nodeCount = computed(() => countNodes(tree.value))

const filteredNodes = computed<DocTreeNode[]>(() => {
  const needle = filter.value.trim().toLowerCase()
  if (!needle) return tree.value
  return filterTree(tree.value, needle)
})

const highlightedRefs = computed<ReadonlySet<string>>(() => {
  const ref = documentStore.focusedRef
  if (!ref) return new Set()
  return new Set([ref])
})

// #303 (design §337) — ancestor chain of the focused element; the tree forces
// these nodes open so the focused row is revealed before the rail scrolls to it.
const revealedRefs = computed<Set<string>>(() =>
  collectAncestorRefs(tree.value, documentStore.focusedRef),
)

async function loadTree(): Promise<void> {
  treeLoading.value = true
  treeError.value = null
  try {
    tree.value = await fetchDocumentTree(props.docId, props.analysis.id)
  } catch (e) {
    treeError.value = (e as Error).message || 'Failed to load tree'
  } finally {
    treeLoading.value = false
  }
}

function onTreeSelect(ref: string): void {
  // Route through the shared focus (drives the bbox highlight, page flip and
  // Properties via the focusTick watcher) and reverse-select a citing step.
  documentStore.focusElement(ref)
  reasoningStore.selectStepByCitation(ref)
}

function onHoverElement(_el: PageElement | null): void {
  // Hover is informational only — selection drives the tree highlight.
}

function onClickElement(el: PageElement, _pageNumber: number): void {
  if (!el.self_ref) return
  documentStore.focusElement(el.self_ref)
  reasoningStore.selectStepByCitation(el.self_ref)
}

// #338 — leave focus mode so every bbox is drawn at full strength again.
// `selectStep(null)` clears the shared focus along with the trace step, so the
// tree, the Properties panel and the timeline all drop the selection together.
// Hidden layers are a filter, not a selection: they stay hidden.
function onShowAll(): void {
  reasoningStore.selectStep(null)
}

onMounted(async () => {
  reasoningStore.reset(props.docId)
  documentStore.setWorkspaceAnalysis(props.analysis)
  await loadTree()
  const first = documentStore.workspacePages[0]?.page_number
  if (first) currentPage.value = first
  // After a tick, so the preview and the tree are mounted and their
  // `focusTick` watchers scroll to the element.
  await nextTick()
  openDeepLink()
})

function openDeepLink(): void {
  if (props.page && documentStore.workspacePages.some((p) => p.page_number === props.page)) {
    currentPage.value = props.page
  }
  if (props.focusRef) documentStore.focusElement(props.focusRef)
}

watch(() => [props.focusRef, props.page], openDeepLink)

// The analysis detail route first supplies page dimensions, then fills in
// Docling elements. Keep the viewer mounted while its overlays arrive.
watch(
  () => props.analysis,
  (analysis) => documentStore.setWorkspaceAnalysis(analysis),
)

watch(
  () => props.analysis.id,
  () => {
    structureOpen.value = false
    propertiesOpen.value = false
    layersOpen.value = false
  },
)

watch(
  () => props.docId,
  async (id) => {
    filter.value = ''
    rightTab.value = 'props'
    reasoningStore.reset(id)
    documentStore.focusElement(null)
    documentStore.setWorkspaceAnalysis(props.analysis)
    await loadTree()
    const first = documentStore.workspacePages[0]?.page_number
    if (first) currentPage.value = first
  },
)

// #303 — citation focus bridge. `focusedRef` is the single source of truth for
// selection: the tree/bbox highlight, the Properties panel and `highlightedRefs`
// all read it directly. This watcher's only job is the side effect those
// computeds can't express — flipping the page when the focused element lives on
// another one. The PDF scroll and tree reveal are driven by `focusTick` inside
// their own components, so a same-ref re-click still re-scrolls. Never switches
// the active right-panel tab.
watch(
  () => documentStore.focusTick,
  () => {
    const ref = documentStore.focusedRef
    if (!ref) return
    const pageOfRef = findPageOfRef(documentStore.workspacePages, ref)
    if (pageOfRef !== null && pageOfRef !== currentPage.value) {
      currentPage.value = pageOfRef
    }
  },
)

// --- pure helpers ----------------------------------------------------------

function countNodes(nodes: readonly DocTreeNode[]): number {
  let n = 0
  for (const node of nodes) {
    n += 1 + countNodes(node.children)
  }
  return n
}

function filterTree(nodes: readonly DocTreeNode[], needle: string): DocTreeNode[] {
  const out: DocTreeNode[] = []
  for (const node of nodes) {
    const childMatches = filterTree(node.children, needle)
    const selfMatch =
      node.label.toLowerCase().includes(needle) || node.type.toLowerCase().includes(needle)
    if (selfMatch || childMatches.length > 0) {
      out.push({ ...node, children: childMatches })
    }
  }
  return out
}

function findPageOfRef(
  pages: readonly { page_number: number; elements: readonly { self_ref?: string }[] }[],
  ref: string,
): number | null {
  for (const page of pages) {
    if (page.elements.some((e) => e.self_ref === ref)) return page.page_number
  }
  return null
}
</script>

<style scoped>
.parse-tab {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.parse-body {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  flex: 1;
  min-height: 0;
}

.parse-drawer--closed {
  width: 38px;
}

.drawer-toggle {
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  margin-left: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  cursor: pointer;
  line-height: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  font-size: 16px;
}

.drawer-toggle:hover {
  color: var(--accent);
  border-color: var(--accent);
}

.collapsed-rail-label {
  writing-mode: vertical-rl;
  text-orientation: mixed;
  align-self: center;
  margin-top: 10px;
  padding: 6px 2px;
  background: none;
  border: none;
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.04em;
  cursor: pointer;
  transition: color var(--transition);
}

.collapsed-rail-label:hover {
  color: var(--accent);
}

.properties-drawer {
  position: relative;
  grid-column: 3;
  grid-row: 1;
  width: 360px;
  min-width: 0;
  /* #303 — the drawer stacks the toggle, the Properties|Ask tab strip and
     the active panel, so it drives the column layout itself. */
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  border-left: 1px solid var(--border);
  background: var(--bg-surface);
  transition: width 180ms ease;
}

/* The drawer already draws the separator and owns the height budget — the
   panels inside it must not redeclare either. */
.properties-drawer :deep(.element-properties),
.properties-drawer :deep(.convo) {
  flex: 1;
  min-height: 0;
  height: auto;
  border-left: none;
}

.properties-drawer--closed {
  width: 38px;
  align-items: center;
}

.parse-body.properties-open {
  grid-template-columns: auto minmax(0, 1fr) 360px;
}

.properties-toggle {
  margin: 10px;
}

.properties-drawer--closed .properties-toggle {
  margin: 10px 0 4px;
}

.properties-drawer:not(.properties-drawer--closed) .properties-toggle {
  left: 8px;
}

.parse-structure {
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--border);
  background: var(--bg-surface);
  min-height: 0;
  overflow: hidden;
  width: 320px;
  transition: width 180ms ease;
}

.parse-structure.parse-drawer--closed {
  width: 38px;
}

.parse-stage-tools {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 8px;
}

.layers-open-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 10px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--transition);
}

.layers-open-btn:hover {
  color: var(--text);
  border-color: var(--border-light);
}

.layers-open-btn.active {
  background: var(--accent-muted);
  border-color: var(--accent);
  color: var(--accent);
}

.layers-open-btn svg {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.layers-open-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--bg-surface);
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.parse-structure-header {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}

.parse-structure.parse-drawer--closed .parse-structure-header {
  justify-content: center;
  padding: 10px 0;
}

.parse-structure.parse-drawer--closed .drawer-toggle {
  margin-left: 0;
}

.parse-structure-title {
  font-size: 13px;
  font-weight: 600;
  margin: 0;
  color: var(--text);
}

.parse-structure-count {
  font-size: 11px;
  color: var(--text-muted);
  font-family: 'IBM Plex Mono', monospace;
}

.parse-structure-actions {
  margin-left: auto;
  display: inline-flex;
  gap: 4px;
}

.tree-action-btn {
  width: 22px;
  height: 22px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  line-height: 1;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  cursor: pointer;
  transition: all var(--transition);
}

.tree-action-btn:hover {
  color: var(--accent);
  border-color: var(--accent);
}

.tree-action-btn svg {
  width: 15px;
  height: 15px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
}

/* #338 — sits in the LAYERS bar's right-aligned action slot. */
.show-all-btn {
  padding: 3px 10px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  font-size: 11px;
  font-family: 'IBM Plex Mono', monospace;
  cursor: pointer;
  transition: all var(--transition);
}

.show-all-btn:hover:not(:disabled) {
  color: var(--accent);
  border-color: var(--accent);
}

.show-all-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.parse-structure-filter {
  margin: 8px 14px;
  padding: 6px 10px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text);
  font-size: 12px;
}

.parse-stage {
  display: flex;
  flex-direction: column;
  padding: 12px 16px;
  overflow: hidden;
  min-height: 0;
}

/* #303 — preview takes the flexible space; the trace dock is a fixed 308px
   strip below it (Comfortable density). Both scroll internally. */
.parse-preview {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.parse-trace-dock {
  flex: 0 0 308px;
  margin-top: 12px;
}

/* #303 — right panel is now tabbed (Properties | Ask), inside the
   collapsible properties drawer. */
.parse-tabs {
  display: flex;
  gap: 2px;
  padding: 0 8px;
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}

.parse-tab-btn {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: none;
  border: none;
  padding: 10px 12px;
  font-size: 12.5px;
  color: var(--text-secondary);
  cursor: pointer;
}

.parse-tab-btn:hover {
  color: var(--text);
}

.parse-tab-btn.active {
  color: var(--text);
  font-weight: 600;
}

.parse-tab-btn.active::after {
  content: '';
  position: absolute;
  left: 8px;
  right: 8px;
  bottom: -1px;
  height: 2px;
  background: var(--accent);
}

.parse-tab-pill {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 10px;
  background: var(--accent-muted);
  color: var(--accent-hover);
  border-radius: 999px;
  padding: 0 6px;
  min-width: 16px;
  text-align: center;
}

.parse-state {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-muted);
  font-size: 13px;
}

.parse-state--empty {
  flex-direction: column;
  gap: 12px;
}
</style>
