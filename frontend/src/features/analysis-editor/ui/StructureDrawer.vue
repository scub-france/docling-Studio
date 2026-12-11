<template>
  <section
    ref="root"
    class="structure-drawer"
    :aria-label="t('analysisEditor.structure')"
    data-e2e="analysis-structure"
  >
    <header class="drawer-head">
      <h2 class="ui-section-title">{{ t('analysisEditor.structure') }}</h2>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        data-e2e="analysis-structure-close"
        :aria-label="t('analysisEditor.structure.close')"
        @click="emit('close')"
      >
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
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
    <div class="drawer-body">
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
import { useElementLabels } from '../scene/elementLabels'

const props = withDefaults(
  defineProps<{
    nodes: readonly StructureNode[]
    selectedIds?: readonly string[]
    loading?: boolean
    failed?: boolean
  }>(),
  { selectedIds: () => [], loading: false, failed: false },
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
    {
      width: 12,
      height: 12,
      viewBox: '0 0 24 24',
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': 2,
      'stroke-linecap': 'round',
      'stroke-linejoin': 'round',
      'aria-hidden': 'true',
    },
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
  position: relative;
  z-index: 8;
  display: flex;
  flex: none;
  width: 300px;
  max-width: 100%;
  box-sizing: border-box;
  flex-direction: column;
  border-right: 1px solid var(--border);
  background: var(--bg-surface);
}
/* Narrow screens: the drawer covers the page instead of squeezing it. */
@media (max-width: 960px) {
  .structure-drawer {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    box-shadow: var(--shadow-lg);
  }
}
.drawer-head {
  display: flex;
  height: 48px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: space-between;
  padding: 0 10px 0 18px;
  border-bottom: 1px solid var(--border);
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
.drawer-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 6px 10px 18px;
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
