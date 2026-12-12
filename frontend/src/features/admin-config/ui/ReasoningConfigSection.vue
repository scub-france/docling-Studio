<template>
  <div class="reasoning-config" data-e2e="reasoning-config-section">
    <div v-if="store.loadError" class="notice error" data-e2e="reasoning-config-load-error">
      {{ store.loadError }}
    </div>

    <template v-else-if="store.view">
      <div v-if="store.view.readOnly" class="notice" data-e2e="reasoning-config-readonly">
        {{ store.view.locked ? t('settings.lock.notice') : t('settings.reasoning.readOnly') }}
      </div>

      <p class="intro" data-e2e="reasoning-config-intro">{{ t('settings.reasoning.intro') }}</p>

      <div class="setting-group">
        <span id="reasoning-enabled-label" class="ui-label setting-label">
          {{ t('settings.reasoning.enabled') }}
          <span
            v-if="store.view.sources.enabled === 'db'"
            class="ui-chip ui-chip--label ui-chip--accent"
            >db</span
          >
        </span>
        <div class="ui-segmented segmented" role="group" aria-labelledby="reasoning-enabled-label">
          <button
            type="button"
            :class="{ active: store.form.enabled }"
            :aria-pressed="store.form.enabled"
            :disabled="store.view.readOnly"
            data-e2e="reasoning-config-enabled"
            @click="store.form.enabled = true"
          >
            {{ t('settings.reasoning.enabledOn') }}
          </button>
          <button
            type="button"
            :class="{ active: !store.form.enabled }"
            :aria-pressed="!store.form.enabled"
            :disabled="store.view.readOnly"
            data-e2e="reasoning-config-disabled"
            @click="store.form.enabled = false"
          >
            {{ t('settings.reasoning.enabledOff') }}
          </button>
        </div>
      </div>

      <!-- Who writes the answers: a grid of providers, then what the chosen one needs. -->
      <div class="setting-group">
        <span id="reasoning-provider-label" class="ui-label setting-label">
          {{ t('settings.reasoning.providerChoice') }}
          <span
            v-if="store.view.sources.provider === 'db'"
            class="ui-chip ui-chip--label ui-chip--accent"
            >db</span
          >
        </span>
        <div
          ref="grid"
          class="provider-grid"
          role="radiogroup"
          aria-labelledby="reasoning-provider-label"
          data-e2e="reasoning-provider-grid"
          @keydown="moveChoice"
        >
          <ProviderTile
            v-for="tile in tiles"
            :id="tile.id"
            :key="tile.id"
            :name="tile.name"
            :logo="tile.logo"
            :status="tile.status"
            :selected="store.form.provider === tile.id"
            :disabled="store.view.readOnly"
            @select="store.form.provider = tile.id"
          />
        </div>
      </div>

      <section
        class="provider-panel"
        :aria-label="chosen.name"
        :data-e2e="`reasoning-connector-${chosen.id}`"
      >
        <header class="panel-head">
          <div class="panel-title">
            <strong>{{ chosen.name }}</strong>
            <span>{{ chosen.description }}</span>
          </div>
          <span
            v-if="chosen.status"
            class="ui-chip"
            :class="{ 'ui-chip--success': chosen.status.tone === 'on' }"
          >
            <span v-if="chosen.status.tone === 'on'" class="ui-chip__dot" aria-hidden="true" />
            {{ chosen.status.label }}
          </span>
        </header>
        <template v-if="chosen.id === 'ollama'">
          <div class="setting-group">
            <label for="reasoning-host" class="ui-label setting-label">
              {{ t('settings.reasoning.host') }}
              <span
                v-if="store.view.sources.ollamaHost === 'db'"
                class="ui-chip ui-chip--label ui-chip--accent"
                >db</span
              >
            </label>
            <div class="host-row">
              <input
                id="reasoning-host"
                v-model="store.form.ollamaHost"
                class="ui-input mono-field"
                type="text"
                :disabled="store.view.readOnly"
                data-e2e="reasoning-config-host"
                spellcheck="false"
              />
              <button
                type="button"
                class="ui-btn"
                :disabled="store.view.readOnly || store.testing || !store.form.ollamaHost.trim()"
                data-e2e="reasoning-config-test"
                @click="store.testConnection()"
              >
                {{ store.testing ? t('settings.reasoning.testing') : t('settings.reasoning.test') }}
              </button>
            </div>
            <div
              v-if="store.testResult"
              class="test-result"
              :class="store.testResult.reachable ? 'ok' : 'fail'"
              data-e2e="reasoning-config-test-result"
            >
              <template v-if="store.testResult.reachable">
                {{ t('settings.reasoning.testOk', { n: store.testResult.models.length }) }}
              </template>
              <template v-else>
                {{ t('settings.reasoning.testFail') }}
                <span v-if="store.testResult.error" class="test-error">
                  — {{ store.testResult.error }}</span
                >
              </template>
            </div>
          </div>

          <div class="setting-group">
            <label for="reasoning-model" class="ui-label setting-label">
              {{ t('settings.reasoning.model') }}
              <span
                v-if="store.view.sources.modelId === 'db'"
                class="ui-chip ui-chip--label ui-chip--accent"
                >db</span
              >
            </label>
            <select
              v-if="modelOptions.length"
              id="reasoning-model"
              v-model="store.form.modelId"
              class="ui-select mono-field"
              :disabled="store.view.readOnly"
              data-e2e="reasoning-config-model"
            >
              <option v-for="model in modelOptions" :key="model" :value="model">
                {{ model }}
              </option>
            </select>
            <input
              v-else
              id="reasoning-model"
              v-model="store.form.modelId"
              class="ui-input mono-field"
              type="text"
              :disabled="store.view.readOnly"
              data-e2e="reasoning-config-model"
              spellcheck="false"
            />
          </div>

          <div class="setting-group">
            <label for="reasoning-max-iterations" class="ui-label setting-label">
              {{ t('settings.reasoning.maxIterations') }}
              <span
                v-if="store.view.sources.maxIterations === 'db'"
                class="ui-chip ui-chip--label ui-chip--accent"
                >db</span
              >
            </label>
            <input
              id="reasoning-max-iterations"
              v-model.number="store.form.maxIterations"
              class="ui-input mono-field iterations-input"
              type="number"
              :min="MAX_ITERATIONS_MIN"
              :max="MAX_ITERATIONS_MAX"
              :disabled="store.view.readOnly"
              data-e2e="reasoning-config-max-iterations"
            />
          </div>
        </template>
        <HostedProviderFields v-else :key="chosen.id" :provider="chosen.id" />
      </section>

      <div v-if="store.saveError" class="notice error" data-e2e="reasoning-config-save-error">
        {{ store.saveError }}
      </div>

      <!-- Save stays a default button: the MCP budgets below own the one
           orange action of the settings screen. -->
      <div class="actions-row">
        <button
          type="button"
          class="ui-btn"
          :disabled="store.view.readOnly || store.saving || !store.dirty"
          data-e2e="reasoning-config-save"
          @click="store.save()"
        >
          {{ store.saving ? t('settings.reasoning.saving') : t('settings.reasoning.save') }}
        </button>
        <button
          type="button"
          class="ui-btn ui-btn--ghost"
          :disabled="store.view.readOnly || store.saving"
          data-e2e="reasoning-config-reset"
          @click="store.reset()"
        >
          {{ t('settings.reasoning.reset') }}
        </button>
      </div>

      <div class="diagnostics" data-e2e="reasoning-config-diagnostics">
        <h3 class="ui-section-title">{{ t('settings.reasoning.diagnostics') }}</h3>
        <div class="diag-row">
          <span class="diag-dot" :class="{ on: store.view.diagnostics.available }" />
          {{
            store.view.diagnostics.available
              ? t('settings.reasoning.available')
              : t('settings.reasoning.unavailable')
          }}
        </div>
        <div class="diag-line">
          {{ t('settings.reasoning.provider') }}:
          <span class="ui-mono">{{ store.view.provider }}</span>
        </div>
        <div class="diag-line provenance ui-mono">{{ store.view.diagnostics.provenance }}</div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { hostOf, PROVIDERS } from '../providers'
import { useAdminConfigStore } from '../store'
import { MAX_ITERATIONS_MAX, MAX_ITERATIONS_MIN, type AskProvider } from '../types'
import HostedProviderFields from './HostedProviderFields.vue'
import ProviderTile from './ProviderTile.vue'
import { useI18n } from '../../../shared/i18n'

const store = useAdminConfigStore()
const { t } = useI18n()
const grid = ref<HTMLElement | null>(null)

// Installed models drive a select after a successful probe; the current value
// stays selectable even when the host doesn't list it (so opening the select
// can never silently change a saved config).
const modelOptions = computed<string[]>(() => {
  if (!store.testResult?.reachable || !store.testResult.models.length) return []
  const models = store.testResult.models
  return models.includes(store.form.modelId) ? models : [store.form.modelId, ...models]
})

type Status = { label: string; tone: 'on' | 'quiet' } | null

/** The state of a provider, as saved: the one in use, else whether it is ready. */
function statusOf(id: AskProvider): Status {
  const view = store.view
  if (!view) return null
  if (view.provider === id && view.enabled && view.diagnostics.available)
    return { label: t('settings.reasoning.connectorActive'), tone: 'on' }
  if (id === 'ollama') return null
  if (id === 'custom')
    return view.customBaseUrl
      ? { label: t('settings.reasoning.connectorConfigured'), tone: 'quiet' }
      : null
  return view.hosted?.[id]?.keySource
    ? { label: t('settings.reasoning.connectorKeySet'), tone: 'quiet' }
    : null
}

const nameOf = (id: AskProvider, name: string) =>
  id === 'custom' ? t('settings.reasoning.customName') : name

const tiles = computed(() =>
  PROVIDERS.map((provider) => ({
    id: provider.id,
    name: nameOf(provider.id, provider.name),
    logo: provider.logo,
    status: statusOf(provider.id),
  })),
)

/** The provider chosen in the form, as its panel heads it. */
const chosen = computed(() => {
  const info = PROVIDERS.find((provider) => provider.id === store.form.provider) ?? PROVIDERS[0]
  let description: string
  if (info.id === 'ollama') description = t('settings.reasoning.connectorLocal')
  else if (info.id === 'custom')
    description = t('settings.reasoning.connectorCustom', {
      host: hostOf(store.form.customBaseUrl) ?? t('settings.reasoning.customRecipient'),
    })
  else description = t('settings.reasoning.connectorHosted', { company: info.company ?? '' })
  return { id: info.id, name: nameOf(info.id, info.name), description, status: statusOf(info.id) }
})

const STEPS: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }

/** Arrow keys move the choice within the grid, as in any group of radios. */
function moveChoice(event: KeyboardEvent): void {
  if (store.view?.readOnly) return
  const index = PROVIDERS.findIndex((provider) => provider.id === store.form.provider)
  let next: number
  if (event.key in STEPS) next = (index + STEPS[event.key] + PROVIDERS.length) % PROVIDERS.length
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = PROVIDERS.length - 1
  else return
  event.preventDefault()
  store.form.provider = PROVIDERS[next].id
  void nextTick(() => grid.value?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus())
}

onMounted(() => {
  void store.load()
})
</script>

<style scoped>
/* Sits inside the Ask section of the settings accordion, which titles it. */
.reasoning-config {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 16px 20px 20px;
}

.setting-group {
  display: flex;
  flex-direction: column;
}

.setting-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

/* Hosts, model ids and counts are machine-written. */
.mono-field {
  font-family: var(--font-mono);
  font-size: 13px;
}

.mono-field:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.iterations-input {
  width: 100px;
}

.host-row {
  display: flex;
  gap: 8px;
}

/* The shared segmented control; wider options and a disabled state. */
.segmented {
  width: fit-content;
}

.segmented > button {
  min-width: 84px;
}

.segmented > button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.actions-row {
  display: flex;
  gap: 8px;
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

.test-error {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

/* What this section drives, said once above its fields. */
.intro {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.5;
}

.notice {
  padding: 8px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 13px;
}

.provider-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(104px, 1fr));
  gap: 8px;
}

/* What the chosen provider needs, under the grid: one place, one at a time. */
.provider-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg, 12px);
  background: var(--bg-surface);
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.panel-title {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.panel-title strong {
  font-size: 14px;
  font-weight: 600;
}

.panel-title span {
  color: var(--text-muted);
  font-size: 13px;
  line-height: 1.45;
}

.notice.error {
  border-color: transparent;
  background: var(--error-muted);
  color: var(--error);
}

.diagnostics {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
}

.diag-row {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--text);
  font-size: 13px;
}

.diag-dot {
  flex-shrink: 0;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--error);
}

.diag-dot.on {
  background: var(--success);
}

.diag-line {
  color: var(--text-muted);
  font-size: 12px;
}

.provenance {
  word-break: break-all;
}
</style>
