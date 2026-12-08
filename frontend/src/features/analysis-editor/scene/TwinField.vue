<template>
  <textarea
    ref="area"
    v-model="draft"
    class="twin-field"
    :class="{ 'twin-field--heading': heading }"
    data-e2e="analysis-editor-text"
    rows="1"
    :aria-label="t('analysisEditor.blockText')"
    @input="commit"
    @focus="editing = true"
    @blur="editing = false"
  />
</template>

<script setup lang="ts">
/**
 * The text of the selected element, editable in place of its row in Side by
 * side. Each keystroke is handed up (the editor folds them into one edit);
 * the field grows with its text.
 */
import { nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from '../../../shared/i18n'

const props = defineProps<{ text: string | null; heading: boolean }>()
const emit = defineEmits<{ edit: [text: string] }>()

const { t } = useI18n()
const area = ref<HTMLTextAreaElement | null>(null)
const draft = ref(props.text ?? '')
const editing = ref(false)

// A preview, undo or redo changes the text; the field follows unless it is being typed in.
watch(
  () => props.text,
  (text) => {
    if (!editing.value) draft.value = text ?? ''
  },
)
watch(draft, () => void nextTick(fit))
onMounted(fit)

function commit(): void {
  if (draft.value !== (props.text ?? '')) emit('edit', draft.value)
}

function fit(): void {
  const el = area.value
  if (!el) return
  el.style.height = 'auto'
  if (el.scrollHeight) el.style.height = `${el.scrollHeight}px`
}

defineExpose({
  /** The view has already brought the row into sight: focusing must not scroll again. */
  focus: () => area.value?.focus({ preventScroll: true }),
})
</script>

<style scoped>
.twin-field {
  display: block;
  min-width: 0;
  flex: 1;
  box-sizing: border-box;
  min-height: 21px;
  margin: 0;
  padding: 0;
  overflow: hidden;
  border: 0;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 13.5px;
  line-height: 21px;
  resize: none;
}
.twin-field:focus {
  outline: none;
}
.twin-field--heading {
  min-height: 24px;
  font-size: 17px;
  font-weight: 600;
  line-height: 24px;
}
</style>
