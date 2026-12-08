<template>
  <div class="structure-item" :data-e2e="`analysis-editor-item-${slug}`">
    <div
      class="structure-row"
      role="treeitem"
      tabindex="0"
      :data-e2e="`analysis-editor-tree-item-${slug}`"
      :data-node-id="node.elementId"
      :aria-label="rowLabel"
      :aria-selected="selected"
      :aria-level="depth + 1"
      :aria-expanded="hasChildren ? !collapsed.has(node.elementId) : undefined"
      :aria-description="
        node.elementId === nextId ? t('analysisEditor.nextInReadingOrder') : undefined
      "
      :class="{
        'structure-row--selected': selected,
        'structure-row--hovered': hovered,
        'structure-row--heading': heading,
        'structure-row--moving': node.elementId === movingId,
        'structure-row--next': node.elementId === nextId,
      }"
      :style="{ paddingLeft: `${4 + depth * 16}px` }"
      :draggable="isMovable(node.elementId)"
      @click="activate"
      @mouseenter="setHovered(node.elementId)"
      @mouseleave="setHovered(null)"
      @keydown.enter.prevent="activate"
      @keydown.space.prevent="activate"
      @keydown.right.prevent="
        hasChildren && collapsed.has(node.elementId) && emit('toggle', node.elementId)
      "
      @keydown.left.prevent="
        hasChildren && !collapsed.has(node.elementId) && emit('toggle', node.elementId)
      "
      @dragstart="emit('drag-start', node.elementId)"
      @dragover.prevent
      @drop.prevent="emit('drop', node.elementId, 'before')"
    >
      <button
        v-if="hasChildren"
        type="button"
        class="disclosure"
        tabindex="-1"
        :aria-label="
          collapsed.has(node.elementId)
            ? t('analysisEditor.expandSection')
            : t('analysisEditor.collapseSection')
        "
        @click.stop="emit('toggle', node.elementId)"
      >
        <svg
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
          :class="{ 'disclosure--closed': collapsed.has(node.elementId) }"
        >
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>
      <span v-else class="disclosure" aria-hidden="true" />
      <input
        v-if="selectMode"
        type="checkbox"
        class="row-check"
        tabindex="-1"
        data-e2e="analysis-editor-merge-select"
        :checked="selected"
        :aria-label="t('analysisEditor.selectRow', { label: node.label })"
        @click.stop
        @change="emit('select', node.elementId, true)"
      />
      <span
        class="type-dot"
        :style="{ background: getElementColor(node.type) }"
        aria-hidden="true"
      />
      <span class="row-label" :title="node.label">{{ node.label }}</span>
      <span
        v-if="changedIds.has(node.elementId)"
        class="edit-dot"
        role="img"
        :aria-label="t('analysisEditor.changed')"
      />
      <span v-if="order !== undefined" class="order-number" aria-hidden="true">{{ order }}</span>
    </div>
    <div v-if="canDrop" class="drop-targets" :style="{ paddingLeft: `${28 + depth * 16}px` }">
      <button
        type="button"
        data-e2e="analysis-editor-move-before"
        @dragover.prevent
        @drop.prevent="emit('drop', node.elementId, 'before')"
        @click="emit('drop', node.elementId, 'before')"
      >
        {{ t('analysisEditor.dropBefore') }}
      </button>
      <button
        type="button"
        data-e2e="analysis-editor-move-after"
        @dragover.prevent
        @drop.prevent="emit('drop', node.elementId, 'after')"
        @click="emit('drop', node.elementId, 'after')"
      >
        {{ t('analysisEditor.dropAfter') }}
      </button>
      <button
        v-if="heading"
        type="button"
        data-e2e="analysis-editor-move-inside"
        @dragover.prevent
        @drop.prevent="emit('drop', node.elementId, 'inside')"
        @click="emit('drop', node.elementId, 'inside')"
      >
        {{ t('analysisEditor.dropInside') }}
      </button>
    </div>
    <div v-if="hasChildren && !collapsed.has(node.elementId)" role="group">
      <StructureRow
        v-for="child in node.children"
        :key="child.elementId"
        :node="child"
        :depth="depth + 1"
        :selected-ids="selectedIds"
        :select-mode="selectMode"
        :moving-id="movingId"
        :blocked-ids="blockedIds"
        :changed-ids="changedIds"
        :collapsed="collapsed"
        :order-by-id="orderById"
        :next-id="nextId"
        :is-movable="isMovable"
        @select="(id, additive) => emit('select', id, additive)"
        @toggle="emit('toggle', $event)"
        @drop="(id, placement) => emit('drop', id, placement)"
        @drag-start="emit('drag-start', $event)"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
/** One row of the structure tree, with its children, its checkbox and its move targets. */
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { getElementColor } from '../../../shared/elementColors'
import { isHeadingType } from '../editorView'
import type { EditorTreeNode } from '../types'
import { useHoverLink } from './hoverLink'

const props = defineProps<{
  node: EditorTreeNode
  depth: number
  selectedIds: ReadonlySet<string>
  selectMode: boolean
  /** The element being moved; its rows offer no target. */
  movingId: string | null
  blockedIds: ReadonlySet<string>
  changedIds: ReadonlySet<string>
  collapsed: ReadonlySet<string>
  orderById?: ReadonlyMap<string, number>
  nextId?: string | null
  isMovable: (id: string) => boolean
}>()

const emit = defineEmits<{
  select: [id: string, additive: boolean]
  toggle: [id: string]
  drop: [targetId: string, placement: 'before' | 'after' | 'inside']
  'drag-start': [id: string]
}>()

const { t } = useI18n()
const { hoveredId, setHovered } = useHoverLink()
/** Lit when its block is under the pointer on the page. */
const hovered = computed(() => hoveredId.value === props.node.elementId)
const slug = computed(
  () =>
    props.node.label
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '') || 'node',
)
const hasChildren = computed(() => props.node.children.length > 0)
const heading = computed(() => isHeadingType(props.node.type))
const selected = computed(() => props.selectedIds.has(props.node.elementId))
const order = computed(() => props.orderById?.get(props.node.elementId))
const canDrop = computed(
  () => Boolean(props.movingId) && !props.blockedIds.has(props.node.elementId),
)
const rowLabel = computed(() =>
  order.value !== undefined
    ? t('analysisEditor.orderItem', { n: order.value, label: props.node.label })
    : props.node.label,
)

/** Click, Enter or Space selects the row; Cmd/Ctrl/Shift, or the select mode, add it. */
function activate(event: MouseEvent | KeyboardEvent): void {
  const additive = props.selectMode || event.metaKey || event.ctrlKey || event.shiftKey
  emit('select', props.node.elementId, additive)
}
</script>

<style scoped>
.structure-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 32px;
  padding-right: 6px;
  border-radius: var(--radius-sm);
  color: var(--text);
  cursor: pointer;
  font-size: 13px;
  transition: background-color 100ms ease;
}
.structure-row:hover,
.structure-row--hovered {
  background: var(--bg-elevated);
}
/* The same ring as the block it lights on the page. */
.structure-row--hovered:not(.structure-row--selected) {
  box-shadow: inset 0 0 0 1px var(--chunk-highlight);
}
.structure-row--selected,
.structure-row--selected:hover {
  background: var(--accent-muted);
}
.structure-row--moving {
  outline: 1px dashed var(--accent);
}
.structure-row:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
.structure-row--heading .row-label {
  font-weight: 600;
}
.disclosure {
  display: inline-flex;
  width: 20px;
  height: 20px;
  flex: none;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}
.disclosure svg {
  transition: transform var(--transition);
}
.disclosure--closed {
  transform: rotate(-90deg);
}
.row-check {
  width: 15px;
  height: 15px;
  flex: none;
  margin: 0 2px;
  accent-color: var(--accent);
}
.type-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
}
.row-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.edit-dot {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--chunk-highlight);
}
.order-number {
  min-width: 20px;
  flex: none;
  color: var(--text-secondary);
  font:
    11px 'IBM Plex Mono',
    monospace;
  text-align: right;
}
.structure-row--selected .order-number {
  color: var(--text);
  font-weight: 600;
}
.structure-row--next {
  box-shadow: inset 2px 0 0 var(--success);
}
.drop-targets {
  display: flex;
  gap: 4px;
  padding-bottom: 4px;
}
.drop-targets button {
  height: 22px;
  padding: 0 7px;
  border: 1px dashed var(--accent);
  border-radius: 4px;
  background: transparent;
  color: var(--text);
  cursor: pointer;
  font:
    10px 'IBM Plex Mono',
    monospace;
}
.drop-targets button:hover {
  background: var(--accent-muted);
}
</style>
