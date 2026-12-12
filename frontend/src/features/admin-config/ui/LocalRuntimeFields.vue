<template>
  <!-- Where the runtime answers, checked as soon as the panel opens. -->
  <div class="field">
    <label :for="`reasoning-${provider}-host`" class="ui-label field-label">
      {{ t('settings.reasoning.localHost', { name }) }}
      <span v-if="hostSource === 'db'" class="ui-chip ui-chip--label ui-chip--accent">db</span>
    </label>
    <div class="field-row">
      <input
        :id="`reasoning-${provider}-host`"
        v-model="host"
        class="ui-input mono-field"
        type="text"
        spellcheck="false"
        :disabled="readOnly"
        :data-e2e="
          provider === 'ollama' ? 'reasoning-config-host' : `reasoning-config-${provider}-host`
        "
      />
      <button
        type="button"
        class="ui-btn"
        :disabled="readOnly || store.testing !== null || !host.trim()"
        :data-e2e="
          provider === 'ollama' ? 'reasoning-config-test' : `reasoning-config-${provider}-test`
        "
        @click="store.testConnection(provider)"
      >
        {{
          store.testing === provider
            ? t('settings.reasoning.testing')
            : probe && !probe.reachable
              ? t('settings.reasoning.retry')
              : t('settings.reasoning.test')
        }}
      </button>
    </div>
    <div
      v-if="probe?.reachable"
      class="test-result ok"
      :data-e2e="`reasoning-config-${provider}-test-result`"
    >
      {{ t('settings.reasoning.localReady', { name, n: probe.models.length }) }}
    </div>
  </div>

  <!-- Level 1 (#470): nothing answers. Say where to get it, how to start it, then Retry. -->
  <div
    v-if="probe && !probe.reachable"
    class="guide"
    :data-e2e="`reasoning-local-${provider}-guide`"
  >
    <p class="guide-title">{{ t('settings.reasoning.localDown', { name }) }}</p>
    <p class="guide-text">{{ t('settings.reasoning.localDownHint', { name }) }}</p>
    <a
      class="ui-btn guide-download"
      :href="runtime.downloadUrl"
      target="_blank"
      rel="noopener noreferrer"
      :data-e2e="`reasoning-local-${provider}-download`"
    >
      {{ t('settings.reasoning.localDownload', { name }) }}
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8" /></svg>
    </a>
    <template v-if="runtime.installCommand">
      <p class="guide-text">{{ t('settings.reasoning.localOrInstall') }}</p>
      <code class="guide-command">{{ runtime.installCommand }}</code>
    </template>
    <p class="guide-text">{{ t('settings.reasoning.localStart') }}</p>
    <code class="guide-command">{{ runtime.startCommand }}</code>
    <p v-if="probe.error" class="guide-error">{{ probe.error }}</p>
  </div>

  <div class="field">
    <label :for="`reasoning-${provider}-model`" class="ui-label field-label">
      {{ t('settings.reasoning.model') }}
      <span v-if="modelSource === 'db'" class="ui-chip ui-chip--label ui-chip--accent">db</span>
    </label>
    <input
      :id="`reasoning-${provider}-model`"
      v-model="model"
      class="ui-input mono-field"
      type="text"
      spellcheck="false"
      :list="`reasoning-${provider}-installed`"
      :disabled="readOnly"
      :data-e2e="
        provider === 'ollama' ? 'reasoning-config-model' : `reasoning-config-${provider}-model`
      "
    />
    <datalist :id="`reasoning-${provider}-installed`">
      <option v-for="installedModel in installed" :key="installedModel" :value="installedModel" />
    </datalist>
    <p v-if="probe?.reachable && model.trim() && !installed.includes(model.trim())" class="hint">
      {{ t('settings.reasoning.localNotInstalled', { name }) }}
    </p>
  </div>

  <!-- Level 2 (#470): it answers. A few models worth having, one click each. -->
  <div v-if="probe?.reachable" class="field" :data-e2e="`reasoning-local-${provider}-models`">
    <span class="ui-label field-label">{{ t('settings.reasoning.localRecommended') }}</span>
    <ul class="models">
      <li
        v-for="item in runtime.recommended"
        :key="item.name"
        class="model-row"
        :data-e2e="`reasoning-local-model-${item.name}`"
      >
        <span class="model-name">{{ item.name }}</span>
        <span class="model-size">{{ formatSize(item.sizeGb) }}</span>
        <span class="model-action">
          <template v-if="pulling(item.name)">
            <span
              class="progress"
              role="progressbar"
              :aria-valuenow="percent ?? undefined"
              aria-valuemin="0"
              aria-valuemax="100"
            >
              <span class="progress-bar" :style="{ width: `${percent ?? 0}%` }" />
            </span>
            <span class="progress-label">{{
              percent === null ? store.pull.step?.status || '…' : `${percent} %`
            }}</span>
            <button
              type="button"
              class="ui-btn ui-btn--ghost"
              data-e2e="reasoning-local-pull-cancel"
              @click="store.cancelPull()"
            >
              {{ t('settings.reasoning.localCancel') }}
            </button>
          </template>
          <span
            v-else-if="model.trim() === item.name && installed.includes(item.name)"
            class="model-chosen"
          >
            {{ t('settings.reasoning.localChosen') }}
          </span>
          <button
            v-else-if="installed.includes(item.name)"
            type="button"
            class="ui-btn ui-btn--ghost"
            :disabled="readOnly"
            :data-e2e="`reasoning-local-choose-${item.name}`"
            @click="model = item.name"
          >
            {{ t('settings.reasoning.localChoose') }}
          </button>
          <button
            v-else
            type="button"
            class="ui-btn"
            :disabled="readOnly || store.pull.running"
            :data-e2e="`reasoning-local-pull-${item.name}`"
            @click="store.pullModel(provider, item.name)"
          >
            {{ t('settings.reasoning.localPull') }}
          </button>
        </span>
      </li>
    </ul>
    <p v-if="pullError" class="test-result fail" data-e2e="reasoning-local-pull-error">
      {{ t('settings.reasoning.localPullFailed', { model: store.pull.model }) }} — {{ pullError }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { LOCAL_RUNTIMES, providerInfo } from '../providers'
import { useAdminConfigStore } from '../store'
import type { LocalProvider } from '../types'
import { useI18n } from '../../../shared/i18n'

const props = defineProps<{ provider: LocalProvider }>()

const store = useAdminConfigStore()
const { t } = useI18n()

const name = computed(() => providerInfo(props.provider).name)
const runtime = computed(() => LOCAL_RUNTIMES[props.provider])
const readOnly = computed(() => store.view?.readOnly ?? true)
const probe = computed(() => store.hostTests[props.provider])
const installed = computed(() => probe.value?.models ?? [])

const host = computed({
  get: () => (props.provider === 'tetra' ? store.form.tetraHost : store.form.ollamaHost),
  set: (value: string) => {
    if (props.provider === 'tetra') store.form.tetraHost = value
    else store.form.ollamaHost = value
  },
})
const model = computed({
  get: () => (props.provider === 'tetra' ? store.form.tetraModel : store.form.modelId),
  set: (value: string) => store.setLocalModel(props.provider, value),
})
const hostSource = computed(
  () => store.view?.sources[props.provider === 'tetra' ? 'tetraHost' : 'ollamaHost'],
)
const modelSource = computed(
  () => store.view?.sources[props.provider === 'tetra' ? 'tetraModel' : 'modelId'],
)

const pulling = (item: string) =>
  store.pull.running && store.pull.provider === props.provider && store.pull.model === item

/** How far the download is, when the runtime says how big it is. */
const percent = computed<number | null>(() => {
  const step = store.pull.step
  if (!step?.total || step.completed === null) return null
  return Math.min(100, Math.floor((step.completed / step.total) * 100))
})

const pullError = computed(() =>
  store.pull.provider === props.provider && !store.pull.running ? store.pull.error : null,
)

const sizeFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 })
const formatSize = (gb: number) =>
  t('settings.reasoning.localSize', { size: sizeFormat.format(gb) })

// Opening the panel asks the runtime whether it answers: the guide or the models follow.
onMounted(() => {
  if (!readOnly.value && !probe.value && host.value.trim())
    void store.testConnection(props.provider)
})
</script>

<style scoped>
.field {
  display: flex;
  flex-direction: column;
}

.field-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.field-row {
  display: flex;
  gap: 8px;
}

.mono-field {
  font-family: var(--font-mono);
  font-size: 13px;
}

.mono-field:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.hint {
  margin: 6px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.test-result {
  margin-top: 6px;
  font-size: 13px;
}

.test-result.ok {
  color: var(--success);
}

.test-result.fail {
  color: var(--error);
}

/* Nothing answers: what to do, in order. */
.guide {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg, 12px);
  background: var(--bg-elevated);
}

.guide-title {
  margin: 0;
  font-weight: 600;
}

.guide-text {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
}

.guide-download {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  text-decoration: none;
}

.guide-download svg {
  width: 12px;
  height: 12px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.guide-command {
  max-width: 100%;
  padding: 6px 8px;
  overflow-x: auto;
  border-radius: 6px;
  background: var(--bg-base, rgba(0, 0, 0, 0.04));
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
  user-select: all;
}

.guide-error {
  margin: 0;
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

/* The recommended models: name, size, one action. */
.models {
  display: flex;
  flex-direction: column;
  margin: 6px 0 0;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg, 12px);
  list-style: none;
}

.model-row {
  display: flex;
  min-height: 44px;
  align-items: center;
  gap: 12px;
  padding: 6px 12px;
}

.model-row + .model-row {
  border-top: 1px solid var(--border);
}

.model-name {
  font-family: var(--font-mono);
  font-size: 13px;
}

.model-size {
  color: var(--text-muted);
  font-size: 12px;
}

.model-action {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.model-chosen {
  color: var(--success);
  font-size: 12px;
}

.progress {
  display: block;
  width: 120px;
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--border);
}

.progress-bar {
  display: block;
  height: 100%;
  background: var(--accent);
  transition: width 0.3s ease;
}

.progress-label {
  min-width: 42px;
  color: var(--text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
</style>
