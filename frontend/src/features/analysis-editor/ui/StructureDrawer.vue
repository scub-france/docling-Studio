<template>
  <section
    class="editor-drawer editor-drawer--left"
    :aria-label="t('analysisEditor.structure')"
    data-e2e="analysis-editor-structure"
  >
    <header class="drawer-head">
      <h2 class="drawer-title">
        <span>{{ t('analysisEditor.structure') }}</span>
        <span class="drawer-count">{{ elementCount }}</span>
      </h2>
      <div class="drawer-actions">
        <button
          type="button"
          class="select-toggle"
          data-e2e="analysis-editor-select-mode"
          :aria-pressed="selectMode"
          :title="t('analysisEditor.selectModeHint')"
          @click="selectMode = !selectMode"
        >
          {{ t('analysisEditor.selectMode') }}
        </button>
        <button
          type="button"
          class="drawer-icon"
          :aria-label="anyOpen ? t('analysisEditor.collapseAll') : t('analysisEditor.expandAll')"
          :title="anyOpen ? t('analysisEditor.collapseAll') : t('analysisEditor.expandAll')"
          @click="toggleAll"
        >
          <svg v-bind="icon" aria-hidden="true">
            <path v-if="anyOpen" d="M7 20l5-5 5 5M7 4l5 5 5-5" />
            <path v-else d="M7 15l5 5 5-5M7 9l5-5 5 5" />
          </svg>
        </button>
        <button
          type="button"
          class="drawer-icon"
          data-e2e="analysis-editor-structure-close"
          :aria-label="t('analysisEditor.closeStructure')"
          @click="emit('close')"
        >
          <svg v-bind="icon" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
      </div>
    </header>
    <div v-if="movingLabel" class="move-banner" role="status">
      <span class="move-title">{{ t('analysisEditor.moveTitle', { label: movingLabel }) }}</span>
      <span class="move-hint">{{ t('analysisEditor.moveHint') }}</span>
      <button type="button" class="move-cancel" @click="emit('cancel-move')">
        {{ t('analysisEditor.cancelMove') }}
      </button>
    </div>
    <div
      ref="body"
      class="drawer-body"
      role="tree"
      :aria-label="t('analysisEditor.structure')"
      :aria-multiselectable="selectMode || undefined"
    >
      <StructureRow
        v-for="node in tree"
        :key="node.elementId"
        :node="node"
        :depth="0"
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
        @toggle="toggleOne"
        @drop="(id, placement) => emit('drop', id, placement)"
        @drag-start="emit('drag-start', $event)"
      />
    </div>
    <footer v-if="layers.length" class="drawer-foot">
      <span class="drawer-title">{{ t('analysisEditor.layers') }}</span>
      <ul class="layer-chips">
        <li v-for="layer in layers" :key="layer.type" class="layer-chip">
          <span
            class="type-dot"
            :style="{ background: getElementColor(layer.type) }"
            aria-hidden="true"
          />
          <span>{{ layer.type }}</span>
          <span class="layer-count">{{ layer.count }}</span>
        </li>
      </ul>
    </footer>
  </section>
</template>

<script setup lang="ts">
/** The structure tree, in a drawer on the left of the page. */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { getElementColor } from '../../../shared/elementColors'
import type { EditorTreeNode } from '../types'
import StructureRow from './StructureRow.vue'

const props = defineProps<{
  tree: readonly EditorTreeNode[]
  elementCount: number
  selectedIds: ReadonlySet<string>
  /** The selected element: the tree scrolls to its row when it is out of sight. */
  revealId?: string | null
  movingId: string | null
  /** Label of the element being moved, shown in the move banner. */
  movingLabel: string | null
  blockedIds: ReadonlySet<string>
  changedIds: ReadonlySet<string>
  orderById?: ReadonlyMap<string, number>
  nextId?: string | null
  isMovable: (id: string) => boolean
  layers: readonly { type: string; count: number }[]
}>()

const emit = defineEmits<{
  select: [id: string, additive: boolean]
  drop: [targetId: string, placement: 'before' | 'after' | 'inside']
  'drag-start': [id: string]
  'cancel-move': []
  close: []
}>()

/** Checkboxes on every row, to merge or delete several elements. */
const selectMode = defineModel<boolean>('selectMode', { default: false })
/** Collapsed rows; kept by the parent so the tree reopens as it was left. */
const collapsed = defineModel<Set<string>>('collapsed', { required: true })

const { t } = useI18n()
const icon = {
  width: 15,
  height: 15,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  'stroke-width': 2,
  'stroke-linecap': 'round',
  'stroke-linejoin': 'round',
} as const

const parentIds = computed(() => {
  const ids: string[] = []
  const visit = (node: EditorTreeNode): void => {
    if (node.children.length) ids.push(node.elementId)
    node.children.forEach(visit)
  }
  props.tree.forEach(visit)
  return ids
})
const anyOpen = computed(() => parentIds.value.some((id) => !collapsed.value.has(id)))

const body = ref<HTMLElement | null>(null)

/** Scroll the row of `revealId` to the middle of the tree, unless it already shows. */
function revealRow(smooth: boolean): void {
  const id = props.revealId
  const container = body.value
  if (!id || !container) return
  const row = container.querySelector<HTMLElement>(`[data-node-id=${JSON.stringify(id)}]`)
  if (!row) return
  const view = container.getBoundingClientRect()
  const box = row.getBoundingClientRect()
  if (box.top >= view.top && box.bottom <= view.bottom) return
  // Glide to a nearby row, jump to a far one: a long glide through the tree is slow.
  const far = Math.abs(box.top - view.top) > 3 * view.height
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  row.scrollIntoView?.({
    block: 'center',
    behavior: smooth && !far && !reduced ? 'smooth' : 'auto',
  })
}

// The row may sit in a section the editor is opening in the same tick.
watch(
  () => props.revealId,
  () => void nextTick(() => revealRow(true)),
)
onMounted(() => revealRow(false))

function toggleOne(id: string): void {
  const next = new Set(collapsed.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  collapsed.value = next
}

function toggleAll(): void {
  collapsed.value = anyOpen.value ? new Set(parentIds.value) : new Set()
}
</script>

<style scoped>
.editor-drawer {
  position: relative;
  z-index: 8;
  display: flex;
  flex: none;
  width: 320px;
  max-width: 100%;
  box-sizing: border-box;
  flex-direction: column;
  background: var(--bg-surface);
}
.editor-drawer--left {
  order: -1;
  border-right: 1px solid var(--border);
}
/* Narrow screens: the drawer covers the page instead of squeezing it. */
@media (max-width: 960px) {
  .editor-drawer--left {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
  }
}
.drawer-head {
  display: flex;
  height: 44px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 8px 0 16px;
  border-bottom: 1px solid var(--border);
}
.drawer-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin: 0;
  color: var(--text-secondary);
  font:
    600 10px 'IBM Plex Mono',
    monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.drawer-count {
  font-weight: 400;
}
.drawer-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}
.select-toggle {
  height: 26px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--bg-elevated);
  color: var(--text-secondary);
  cursor: pointer;
  font:
    11px 'IBM Plex Mono',
    monospace;
}
.select-toggle[aria-pressed='true'] {
  border-color: var(--accent);
  background: var(--accent-muted);
  color: var(--text);
}
.drawer-icon {
  display: inline-flex;
  width: 28px;
  height: 28px;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}
.drawer-icon:hover {
  background: var(--bg-elevated);
  color: var(--text);
}
.move-banner {
  display: flex;
  flex: none;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  margin: 8px 8px 0;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--accent-muted);
}
.move-title {
  font-size: 13px;
  font-weight: 500;
}
.move-hint {
  color: var(--text-secondary);
  font-size: 12px;
}
.move-cancel {
  height: 26px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text);
  cursor: pointer;
  font-size: 12px;
}
.drawer-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 6px 8px;
}
.drawer-foot {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 8px;
  padding: 12px 16px;
  border-top: 1px solid var(--border);
}
.layer-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.layer-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border: 1px solid var(--border);
  border-radius: 16px;
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font:
    11px 'IBM Plex Mono',
    monospace;
}
.layer-count {
  color: var(--text);
  font-size: 10px;
}
.type-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
}
</style>
