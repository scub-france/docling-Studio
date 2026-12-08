<template>
  <aside
    v-if="node"
    class="nd-panel"
    data-e2e="node-details-panel"
    role="complementary"
    :aria-label="t('graph.nodeDetails')"
  >
    <header class="nd-header">
      <!-- The node colour sits on the dot, as in the graph legend. -->
      <span class="ui-chip ui-chip--label nd-kind-chip">
        <span class="ui-chip__dot" :style="{ background: kindColor }" />
        {{ kindLabel }}
      </span>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        :aria-label="t('graph.close')"
        :title="t('graph.close')"
        @click="$emit('close')"
      >
        <svg
          class="nd-close-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M6 6l12 12M18 6 6 18" />
        </svg>
      </button>
    </header>

    <dl class="nd-fields">
      <template v-if="selfRef">
        <dt>self_ref</dt>
        <dd class="nd-mono">{{ selfRef }}</dd>
      </template>

      <template v-if="doclingLabel">
        <dt>docling_label</dt>
        <dd class="nd-mono">{{ doclingLabel }}</dd>
      </template>

      <template v-if="level != null">
        <dt>level</dt>
        <dd class="nd-mono">{{ level }}</dd>
      </template>

      <template v-if="pageNo != null">
        <dt>{{ t('graph.page') }}</dt>
        <dd class="nd-mono">p.{{ pageNo }}</dd>
      </template>

      <template v-if="chunkIndex != null">
        <dt>chunk index</dt>
        <dd class="nd-mono">#{{ chunkIndex }}</dd>
      </template>
    </dl>

    <section v-if="text" class="nd-text-block">
      <h4 class="ui-section-title">{{ t('graph.text') }}</h4>
      <p class="nd-text">{{ text }}</p>
    </section>

    <section v-if="provs.length > 0" class="nd-provs-block">
      <h4 class="ui-section-title">
        {{ t('graph.provenances').replace('{n}', String(provs.length)) }}
      </h4>
      <ul class="nd-provs">
        <li v-for="(p, i) in provs" :key="i" class="nd-prov">
          <span class="nd-prov-page">p.{{ p.page_no ?? '?' }}</span>
          <span class="nd-prov-bbox">
            [{{ formatCoord(p.bbox_l) }}, {{ formatCoord(p.bbox_t) }}, {{ formatCoord(p.bbox_r) }},
            {{ formatCoord(p.bbox_b) }}]
          </span>
          <span v-if="p.coord_origin" class="nd-prov-origin">{{ p.coord_origin }}</span>
        </li>
      </ul>
    </section>

    <section v-if="contents && contents.length > 0" class="nd-contents-block">
      <h4 class="ui-section-title">
        {{ t('graph.contains').replace('{n}', String(contents.length)) }}
      </h4>
      <ul class="nd-contents">
        <li v-for="child in contents" :key="child.id">
          <button
            type="button"
            class="nd-child"
            :data-e2e="`node-details-child-${child.id}`"
            @click="$emit('navigate', child)"
          >
            <span class="ui-chip ui-chip--label nd-child-chip" :title="child.label ?? child.group">
              <span class="ui-chip__dot" :style="{ background: graphNodeColor(child) }" />
              {{ getKindLabel(child) }}
            </span>
            <span class="nd-child-text">{{ formatPreviewText(child) }}</span>
          </button>
        </li>
      </ul>
    </section>
  </aside>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import { useI18n } from '../../../shared/i18n'
import type { GraphNode, GraphProvenance } from '../graphApi'
import { graphNodeColor } from '../graphColors'

const props = defineProps<{
  node: GraphNode | null
  /**
   * Nodes whose compound parent (PARENT_OF or synthetic section scope) is the
   * currently-selected node. Computed upstream in GraphView so we don't have
   * to re-walk the whole edge list here. Empty or null for leaf nodes.
   */
  contents?: readonly GraphNode[] | null
}>()
defineEmits<{
  close: []
  /** User clicked a child row — GraphView pans + swaps selection. */
  navigate: [node: GraphNode]
}>()

const { t } = useI18n()

const kindLabel = computed<string>(() => {
  const n = props.node
  if (!n) return ''
  if (n.group === 'document') return 'Document'
  if (n.group === 'page') return 'Page'
  if (n.group === 'chunk') return 'Chunk'
  return n.label ?? 'Element'
})

const kindColor = computed<string>(() => (props.node ? graphNodeColor(props.node) : '#64748B'))

const selfRef = computed(() => props.node?.self_ref ?? null)
const doclingLabel = computed(() => (props.node?.docling_label as string | undefined) ?? null)
const level = computed<number | null>(() => {
  const v = props.node?.level
  return typeof v === 'number' ? v : null
})
const pageNo = computed<number | null>(() => {
  const v = props.node?.page_no ?? props.node?.prov_page
  return typeof v === 'number' ? v : null
})
const chunkIndex = computed<number | null>(() => {
  const v = props.node?.chunk_index
  return typeof v === 'number' ? v : null
})
const text = computed<string>(() => (props.node?.text as string | undefined) ?? '')
const provs = computed<GraphProvenance[]>(() => (props.node?.provs as GraphProvenance[]) ?? [])

function formatCoord(n: number | null | undefined): string {
  if (n == null) return '—'
  return n.toFixed(1)
}

// Label helper factored so it works for children too, not just the
// currently-selected node. Keep it consistent with the chips above.
function getKindLabel(n: GraphNode): string {
  if (n.group === 'document') return 'Document'
  if (n.group === 'page') return 'Page'
  if (n.group === 'chunk') return 'Chunk'
  return n.label ?? 'Element'
}

/**
 * Short label for a child row. Prefer the node's own text (truncated), fall
 * back to its self_ref so users can still recognise / debug missing text.
 */
function formatPreviewText(n: GraphNode): string {
  const raw = (n.text as string | undefined) ?? ''
  const clean = raw.replace(/\s+/g, ' ').trim()
  if (clean) return clean.length > 80 ? clean.slice(0, 80) + '…' : clean
  if (n.group === 'page') return `p.${n.page_no ?? '?'}`
  if (n.group === 'chunk') return `chunk #${n.chunk_index ?? '?'}`
  return n.self_ref ?? n.id
}
</script>

<style scoped>
.nd-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
  width: 320px;
  flex: 0 0 320px;
  height: 100%;
  padding: 14px 16px;
  overflow-y: auto;
  border-left: 1px solid var(--border);
  background: var(--bg-surface);
}

.nd-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.nd-kind-chip {
  color: var(--text);
}

.nd-close-icon {
  width: 15px;
  height: 15px;
}

/* Field names are the graph's own keys (self_ref, docling_label): mono. */
.nd-fields {
  display: grid;
  grid-template-columns: 100px 1fr;
  gap: 7px 10px;
  margin: 0;
  font-size: 12px;
}

.nd-fields dt {
  align-self: center;
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 10px;
}

.nd-fields dd {
  margin: 0;
  min-width: 0;
  color: var(--text);
  overflow-wrap: anywhere;
}

.nd-mono {
  font-family: var(--font-mono);
  font-size: 11px;
}

.nd-text-block,
.nd-provs-block,
.nd-contents-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}

.nd-text {
  margin: 0;
  color: var(--text);
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
}

.nd-provs {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.nd-prov {
  display: grid;
  grid-template-columns: 40px 1fr auto;
  align-items: baseline;
  gap: 6px;
  padding: 5px 8px;
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  font-family: var(--font-mono);
  font-size: 10px;
}

.nd-prov-page {
  color: var(--text);
  font-weight: 600;
}

.nd-prov-bbox {
  color: var(--text-secondary);
}

.nd-prov-origin {
  color: var(--text-muted);
  text-transform: lowercase;
}

.nd-contents {
  display: flex;
  flex-direction: column;
  gap: 2px;
  /* Cap the list height so a section with hundreds of paragraphs doesn't
   * blow the panel out. Scroll internally above that. */
  max-height: 340px;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}

.nd-child {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 6px 8px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--transition);
}

.nd-child:hover {
  background: var(--bg-elevated);
}

.nd-child:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.nd-child-chip {
  flex: 0 0 auto;
}

.nd-child-text {
  flex: 1 1 auto;
  display: -webkit-box;
  overflow: hidden;
  color: var(--text);
  font-size: 12px;
  line-height: 1.4;
  text-overflow: ellipsis;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

@media (prefers-reduced-motion: reduce) {
  .nd-child {
    transition: none;
  }
}
</style>
