<template>
  <section
    ref="root"
    class="ui-drawer ui-drawer--left structure-drawer"
    :aria-label="t('analysisEditor.structure')"
    data-e2e="analysis-structure"
  >
    <header class="ui-drawer__head">
      <h2 class="ui-section-title structure-title">
        {{ t('analysisEditor.structure') }}
        <!-- How many blocks the analysis holds, beside the outline they make. -->
        <template v-if="blockCount !== null">
          <span class="structure-sep" aria-hidden="true">·</span>
          <span class="structure-count" data-e2e="analysis-structure-count">{{ blockLabel }}</span>
        </template>
      </h2>
      <CloseButton
        data-e2e="analysis-structure-close"
        :label="t('analysisEditor.structure.close')"
        @click="emit('close')"
      />
    </header>
    <div class="drawer-filter">
      <div class="ui-segmented filter" role="group" :aria-label="t('analysisEditor.structure')">
        <button
          type="button"
          :aria-pressed="filter === 'headings'"
          data-e2e="analysis-structure-filter-headings"
          @click="filter = 'headings'"
        >
          {{ t('analysisEditor.structure.headings') }}
        </button>
        <button
          type="button"
          :aria-pressed="filter === 'all'"
          data-e2e="analysis-structure-filter-all"
          @click="filter = 'all'"
        >
          {{ t('analysisEditor.structure.all') }}
        </button>
      </div>
    </div>
    <div class="ui-drawer__body">
      <p v-if="stateMessage" class="structure-state">{{ stateMessage }}</p>
      <div v-else class="structure-tree">
        <StructureTree />
      </div>
    </div>
  </section>
</template>

<script lang="ts">
/** One node of the outline of a parsed document, in reading order. */
export interface StructureNode {
  id: string
  type: string
  label: string
  children: StructureNode[]
}
</script>

<script setup lang="ts">
/**
 * The outline of the parsed document, in a drawer on the left of the scene.
 * Prop-driven: it shows the tree it is given and tells which row was picked.
 */
import { computed, h, nextTick, ref, watch, type VNode } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { CloseButton } from '../../../shared/ui'
import { useElementLabels } from '../scene/elementLabels'

const props = withDefaults(
  defineProps<{
    nodes: readonly StructureNode[]
    selectedIds?: readonly string[]
    loading?: boolean
    failed?: boolean
    /** The blocks of the analysis, all pages together; null leaves the count out. */
    blockCount?: number | null
  }>(),
  { selectedIds: () => [], loading: false, failed: false, blockCount: null },
)

const emit = defineEmits<{
  pick: [id: string]
  close: []
}>()

const { t } = useI18n()
const { typeLabel } = useElementLabels()

type Filter = 'headings' | 'all'
const filter = ref<Filter>('headings')
const collapsed = ref(new Set<string>())
const root = ref<HTMLElement | null>(null)

/** Indentation stops growing past this depth, so deep trees stay readable. */
const MAX_INDENT_DEPTH = 8
const INDENT_PX = 14

const HEADING_TYPES = new Set(['title', 'section_header'])
const isHeading = (node: StructureNode) => HEADING_TYPES.has(node.type)

/** Headings only, nested as they were; a heading under a dropped node takes its place. */
function headingsOnly(nodes: readonly StructureNode[]): StructureNode[] {
  return nodes.flatMap((node) =>
    isHeading(node)
      ? [{ ...node, children: headingsOnly(node.children) }]
      : headingsOnly(node.children),
  )
}

const visibleTree = computed<readonly StructureNode[]>(() =>
  filter.value === 'all' ? props.nodes : headingsOnly(props.nodes),
)

/** The parent of every visible node, to unfold the way to a selected one. */
const parentOf = computed(() => {
  const parents = new Map<string, string | null>()
  const walk = (nodes: readonly StructureNode[], parent: string | null) => {
    for (const node of nodes) {
      parents.set(node.id, parent)
      walk(node.children, node.id)
    }
  }
  walk(visibleTree.value, null)
  return parents
})

const selectedSet = computed(() => new Set(props.selectedIds))

const blockLabel = computed(() =>
  props.blockCount === 1
    ? t('analysisEditor.blocksOne')
    : t('analysisEditor.blocksMany', { n: props.blockCount ?? 0 }),
)

const stateMessage = computed(() => {
  if (props.loading) return t('analysisEditor.structure.loading')
  if (props.failed) return t('analysisEditor.structure.failed')
  if (!props.nodes.length) return t('analysisEditor.structure.empty')
  if (!visibleTree.value.length) return t('analysisEditor.structure.noHeadings')
  return ''
})

function tagOf(type: string): string {
  switch (type) {
    case 'title':
    case 'section_header':
      return 'H'
    case 'text':
    case 'paragraph':
      return '¶'
    case 'list_item':
    case 'list':
      return '•'
    case 'picture':
    case 'chart':
      return 'IMG'
    case 'table':
    case 'document_index':
      return 'TBL'
    default:
      return type.slice(0, 3).toUpperCase()
  }
}

function labelOf(node: StructureNode): string {
  const label = node.label.trim()
  return !label || label === node.type ? typeLabel({ type: node.type, headingLevel: null }) : label
}

function toggle(id: string): void {
  const next = new Set(collapsed.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  collapsed.value = next
}

const chevron = () =>
  h(
    'svg',
    { class: 'ui-icon ui-icon--12 ui-icon--regular', viewBox: '0 0 24 24', 'aria-hidden': 'true' },
    [h('path', { d: 'M9 6l6 6-6 6' })],
  )

function renderLevel(nodes: readonly StructureNode[], depth: number): VNode {
  return h(
    'ul',
    { class: 'tree-list' },
    nodes.map((node) => {
      const hasChildren = node.children.length > 0
      const open = hasChildren && !collapsed.value.has(node.id)
      const label = labelOf(node)
      const selected = selectedSet.value.has(node.id)
      return h('li', { key: node.id, class: 'tree-item' }, [
        h(
          'div',
          {
            class: 'tree-line',
            style: { paddingLeft: `${Math.min(depth, MAX_INDENT_DEPTH) * INDENT_PX}px` },
          },
          [
            hasChildren
              ? h(
                  'button',
                  {
                    type: 'button',
                    class: ['tree-toggle', { 'tree-toggle--open': open }],
                    'aria-expanded': open ? 'true' : 'false',
                    'aria-label': open
                      ? t('analysisEditor.structure.collapse')
                      : t('analysisEditor.structure.expand'),
                    'data-e2e': 'analysis-structure-toggle',
                    onClick: () => toggle(node.id),
                  },
                  [chevron()],
                )
              : h('span', { class: 'tree-toggle-space', 'aria-hidden': 'true' }),
            h(
              'button',
              {
                type: 'button',
                class: ['tree-row', { 'tree-row--heading': isHeading(node) }],
                title: label,
                'aria-current': selected ? 'true' : undefined,
                'data-e2e': 'analysis-structure-row',
                'data-id': node.id,
                onClick: () => emit('pick', node.id),
              },
              [
                h('span', { class: 'tree-tag', 'aria-hidden': 'true' }, tagOf(node.type)),
                h('span', { class: 'tree-label' }, label),
              ],
            ),
          ],
        ),
        open ? renderLevel(node.children, depth + 1) : null,
      ])
    }),
  )
}

/** The tree, drawn by a render function: a template cannot recurse inside one file. */
const StructureTree = () => renderLevel(visibleTree.value, 0)

/** Unfold the way to the first selected row shown, then bring it into view. */
watch(
  () => props.selectedIds,
  async (ids) => {
    const target = ids.find((id) => parentOf.value.has(id))
    if (!target) return
    const ancestors: string[] = []
    let parent = parentOf.value.get(target) ?? null
    while (parent) {
      ancestors.push(parent)
      parent = parentOf.value.get(parent) ?? null
    }
    if (ancestors.some((id) => collapsed.value.has(id))) {
      const next = new Set(collapsed.value)
      for (const id of ancestors) next.delete(id)
      collapsed.value = next
    }
    await nextTick()
    const rows = root.value?.querySelectorAll<HTMLElement>('[data-e2e="analysis-structure-row"]')
    const row = Array.from(rows ?? []).find((el) => el.dataset.id === target)
    if (row && typeof row.scrollIntoView === 'function') row.scrollIntoView({ block: 'nearest' })
  },
)
</script>

<style scoped>
.structure-drawer {
  width: 300px;
}
.structure-title {
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.structure-sep,
.structure-count {
  color: var(--text-muted);
  font-weight: 400;
}
.drawer-filter {
  flex: none;
  padding: 10px 18px 4px;
}
.filter {
  display: flex;
}
.filter > button {
  flex: 1;
}
.ui-drawer__body {
  padding-right: 10px;
  padding-left: 10px;
}
.structure-state {
  margin: 12px 8px 0;
  color: var(--text-secondary);
  font-size: 13px;
}
.structure-tree :deep(.tree-list) {
  margin: 0;
  padding: 0;
  list-style: none;
}
.structure-tree :deep(.tree-line) {
  display: flex;
  align-items: center;
  gap: 2px;
}
.structure-tree :deep(.tree-toggle),
.structure-tree :deep(.tree-toggle-space) {
  display: inline-flex;
  width: 20px;
  height: 20px;
  flex: none;
  align-items: center;
  justify-content: center;
}
.structure-tree :deep(.tree-toggle) {
  padding: 0;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition:
    background var(--transition),
    color var(--transition);
}
.structure-tree :deep(.tree-toggle svg) {
  transition: transform 150ms var(--ease-out, ease-out);
}
.structure-tree :deep(.tree-toggle--open svg) {
  transform: rotate(90deg);
}
.structure-tree :deep(.tree-toggle:hover) {
  background: var(--bg-elevated);
  color: var(--text);
}
.structure-tree :deep(.tree-row) {
  display: flex;
  min-width: 0;
  height: 28px;
  flex: 1;
  align-items: center;
  gap: 8px;
  padding: 0 8px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition:
    background var(--transition),
    color var(--transition);
}
.structure-tree :deep(.tree-row--heading) {
  color: var(--text);
  font-weight: 600;
}
.structure-tree :deep(.tree-row:hover) {
  background: var(--bg-elevated);
}
.structure-tree :deep(.tree-row[aria-current='true']) {
  background: var(--accent-muted);
  color: var(--accent-text);
}
.structure-tree :deep(.tree-row:focus-visible),
.structure-tree :deep(.tree-toggle:focus-visible) {
  outline: none;
  box-shadow: var(--focus-ring);
}
.structure-tree :deep(.tree-tag) {
  flex: none;
  min-width: 22px;
  color: var(--text-muted);
  font: 500 11px var(--font-mono);
  letter-spacing: 0.02em;
}
.structure-tree :deep(.tree-row[aria-current='true'] .tree-tag) {
  color: inherit;
}
.structure-tree :deep(.tree-label) {
  overflow: hidden;
  min-width: 0;
  flex: 1;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@media (prefers-reduced-motion: reduce) {
  .structure-tree :deep(.tree-toggle),
  .structure-tree :deep(.tree-toggle svg),
  .structure-tree :deep(.tree-row) {
    transition: none;
  }
}
</style>
