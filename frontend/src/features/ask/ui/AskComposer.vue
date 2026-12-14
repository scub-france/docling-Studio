<template>
  <form class="composer" @submit.prevent="submit">
    <div class="composer-pill">
      <textarea
        ref="field"
        v-model="question"
        class="composer-input"
        rows="1"
        :placeholder="placeholder ?? t('ask.placeholder')"
        :aria-label="placeholder ?? t('ask.placeholder')"
        :disabled="disabled"
        maxlength="2000"
        :data-e2e="hooks.input"
        @input="grow"
        @keydown="onKeydown"
      />
      <button
        v-if="running"
        type="button"
        class="composer-send composer-send--stop"
        :aria-label="t('ask.stop')"
        :title="t('ask.stop')"
        :data-e2e="hooks.stop"
        @click="emit('stop')"
      >
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
          <rect width="12" height="12" rx="2.5" fill="currentColor" />
        </svg>
      </button>
      <button
        v-else
        type="submit"
        class="composer-send"
        :disabled="!canSend"
        :aria-label="t('ask.send')"
        :title="t('ask.send')"
        :data-e2e="hooks.run"
      >
        <svg class="ui-icon ui-icon--bold" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 19V5M6 11l6-6 6 6" />
        </svg>
      </button>
    </div>
    <!-- Where the question is asked: the section of the selected block, or the whole
         document. Another feature says its own scope there (slot `scope`). -->
    <div class="composer-scope">
      <slot name="scope">
        <span
          class="scope-chip"
          :class="{ 'scope-chip--section': scope }"
          :data-scope="scope ? scope.ref : 'document'"
          data-e2e="ask-scope"
        >
          <svg class="ui-icon ui-icon--12 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
            <path v-if="scope" d="M4 6h16M4 12h10M4 18h13" />
            <path v-else d="M7 3h8l4 4v14H7zM15 3v4h4" />
          </svg>
          <span class="scope-chip__label">{{ scope ? scope.title : t('ask.scope.document') }}</span>
          <button
            v-if="scope"
            type="button"
            class="scope-chip__clear"
            :aria-label="t('ask.scope.clear')"
            :title="t('ask.scope.clear')"
            data-e2e="ask-scope-clear"
            @click="emit('clear-scope')"
          >
            <CloseIcon class="scope-chip__clear-icon" />
          </button>
        </span>
      </slot>
    </div>
  </form>
</template>

<script setup lang="ts">
/**
 * Where a question is written: one rounded field with its send button, and
 * under it the scope of the question. While a turn runs, the button stops it.
 * Chat (#483) writes its questions here too, under its own test hooks and
 * with its own scope line.
 */
import { computed, nextTick, ref } from 'vue'
import { useI18n } from '@/shared/i18n'
import { CloseIcon } from '@/shared/ui/icons'
import type { AskScope } from '../types'

/** The `data-e2e` names of the field and its two buttons. */
export interface ComposerHooks {
  input: string
  run: string
  stop: string
}

const props = withDefaults(
  defineProps<{
    /** The section the question is asked inside; null for the whole document. */
    scope: AskScope | null
    running: boolean
    /** The document is not there yet: nothing can be asked. */
    disabled: boolean
    /** What the empty field says; Ask's own words by default. */
    placeholder?: string
    hooks?: ComposerHooks
  }>(),
  {
    placeholder: undefined,
    hooks: () => ({ input: 'ask-composer-input', run: 'ask-run-btn', stop: 'ask-stop' }),
  },
)
const emit = defineEmits<{ ask: [question: string]; stop: []; 'clear-scope': [] }>()

const { t } = useI18n()
const question = ref('')
const field = ref<HTMLTextAreaElement | null>(null)

const canSend = computed(() => !props.disabled && !props.running && Boolean(question.value.trim()))

/** The field grows with its text, up to a few lines. */
function grow(): void {
  const el = field.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 132)}px`
}

function submit(): void {
  // What is in the field counts, even typed by a tool that fires no input event.
  const text = (field.value?.value ?? question.value).trim()
  if (props.disabled || props.running || !text) return
  emit('ask', text)
  question.value = ''
  void nextTick(grow)
}

/**
 * Enter sends, Shift+Enter starts a new line; Escape leaves the field, so the
 * next one closes what is open around it. Some drivers send a key without its
 * name: its code is read too.
 */
function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' || event.keyCode === 27) {
    field.value?.blur()
    return
  }
  const enter = event.key === 'Enter' || event.keyCode === 13
  if (!enter || event.shiftKey || event.isComposing) return
  event.preventDefault()
  submit()
}

defineExpose({
  focus(): void {
    field.value?.focus()
  },
})
</script>

<style scoped>
.composer {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 8px;
  padding: 6px 16px 14px;
}
/* A floating pill: the one place where the reader writes. */
.composer-pill {
  display: flex;
  min-height: 50px;
  box-sizing: border-box;
  align-items: flex-end;
  gap: 8px;
  padding: 7px 7px 7px 18px;
  border: 1px solid var(--border-light);
  border-radius: 25px;
  background: var(--bg-surface);
  box-shadow: var(--shadow-md);
  transition:
    border-color var(--transition),
    box-shadow var(--transition);
}
.composer-pill:focus-within {
  border-color: var(--accent);
  box-shadow: var(--shadow-md), var(--focus-ring);
}
.composer-input {
  flex: 1;
  min-width: 0;
  max-height: 132px;
  box-sizing: border-box;
  margin: 0;
  padding: 8px 0;
  border: 0;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 14px;
  line-height: 1.45;
  resize: none;
}
.composer-input:focus {
  outline: none;
}
.composer-input::placeholder {
  color: var(--text-muted);
}
.composer-send {
  display: inline-flex;
  width: 36px;
  height: 36px;
  flex: none;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 4px 14px -2px color-mix(in srgb, var(--accent) 60%, transparent);
  color: var(--on-primary);
  cursor: pointer;
  transition:
    background-color var(--transition),
    box-shadow var(--transition),
    transform 120ms var(--ease-out);
}
.composer-send:hover:not(:disabled) {
  background: var(--accent-hover);
  transform: translateY(-1px);
}
.composer-send:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.composer-send:disabled {
  background: var(--bg-elevated);
  box-shadow: none;
  color: var(--text-faint);
  cursor: not-allowed;
}
.composer-send--stop {
  background: var(--text);
  box-shadow: none;
  color: var(--bg-surface);
}
.composer-send--stop:hover:not(:disabled) {
  background: var(--text-secondary);
}
.composer-scope {
  display: flex;
  min-width: 0;
  padding-left: 6px;
}
.scope-chip {
  display: inline-flex;
  min-width: 0;
  max-width: 100%;
  height: 24px;
  box-sizing: border-box;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
}
.scope-chip--section {
  padding-right: 4px;
  background: var(--accent-muted);
  color: var(--accent-text);
}
.scope-chip__label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.scope-chip__clear {
  display: inline-flex;
  width: 18px;
  height: 18px;
  flex: none;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: inherit;
  cursor: pointer;
}
.scope-chip__clear-icon {
  width: 10px;
  height: 10px;
  stroke-width: 2.6;
}
.scope-chip__clear:hover {
  background: color-mix(in srgb, var(--accent) 22%, transparent);
}
.scope-chip__clear:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
@media (prefers-reduced-motion: reduce) {
  .composer-pill,
  .composer-send {
    transition: none;
  }
  .composer-send:hover:not(:disabled) {
    transform: none;
  }
}
</style>
