<template>
  <div class="reasoning-config" data-e2e="reasoning-config-section">
    <div v-if="store.loadError" class="notice error" data-e2e="reasoning-config-load-error">
      {{ store.loadError }}
    </div>

    <template v-else-if="store.view">
      <div v-if="store.view.readOnly" class="notice" data-e2e="reasoning-config-readonly">
        {{ t('settings.reasoning.readOnly') }}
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

      <!-- Who writes the answers: a model on this machine, or Claude. -->
      <div class="setting-group">
        <span id="reasoning-provider-label" class="ui-label setting-label">
          {{ t('settings.reasoning.providerChoice') }}
          <span
            v-if="store.view.sources.provider === 'db'"
            class="ui-chip ui-chip--label ui-chip--accent"
            >db</span
          >
        </span>
        <div class="ui-segmented segmented" role="group" aria-labelledby="reasoning-provider-label">
          <button
            type="button"
            :class="{ active: store.form.provider === 'ollama' }"
            :aria-pressed="store.form.provider === 'ollama'"
            :disabled="store.view.readOnly"
            data-e2e="reasoning-config-provider-ollama"
            @click="store.form.provider = 'ollama'"
          >
            {{ t('settings.reasoning.providerOllama') }}
          </button>
          <button
            type="button"
            :class="{ active: store.form.provider === 'anthropic' }"
            :aria-pressed="store.form.provider === 'anthropic'"
            :disabled="store.view.readOnly"
            data-e2e="reasoning-config-provider-anthropic"
            @click="store.form.provider = 'anthropic'"
          >
            {{ t('settings.reasoning.providerAnthropic') }}
          </button>
        </div>
      </div>

      <template v-if="store.form.provider === 'ollama'">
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
            <option v-for="model in modelOptions" :key="model" :value="model">{{ model }}</option>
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

      <template v-else>
        <!-- Said before the key is typed: with Claude, what Ask reads leaves the machine. -->
        <p class="notice notice--out" data-e2e="reasoning-config-remote-notice">
          {{ t('settings.reasoning.remoteNotice') }}
        </p>

        <div class="setting-group">
          <label for="reasoning-anthropic-key" class="ui-label setting-label">
            {{ t('settings.reasoning.apiKey') }}
            <span
              v-if="store.view.anthropicKeySource === 'db'"
              class="ui-chip ui-chip--label ui-chip--accent"
              >db</span
            >
          </label>
          <div class="host-row">
            <!-- Write-only: the saved key is never sent back to the page. -->
            <input
              id="reasoning-anthropic-key"
              v-model="store.form.anthropicApiKey"
              class="ui-input mono-field"
              type="password"
              autocomplete="new-password"
              spellcheck="false"
              :placeholder="keyPlaceholder"
              :disabled="store.view.readOnly || store.form.forgetAnthropicKey"
              data-e2e="reasoning-config-anthropic-key"
            />
            <button
              type="button"
              class="ui-btn"
              :disabled="store.view.readOnly || store.keyTesting || !canTestKey"
              data-e2e="reasoning-config-anthropic-test"
              @click="store.testAnthropic()"
            >
              {{
                store.keyTesting ? t('settings.reasoning.testing') : t('settings.reasoning.testKey')
              }}
            </button>
          </div>
          <p class="key-state" data-e2e="reasoning-config-anthropic-key-state">
            {{ keyState }}
            <button
              v-if="store.view.anthropicKeySource === 'db' && !store.view.readOnly"
              type="button"
              class="key-forget"
              data-e2e="reasoning-config-anthropic-forget"
              @click="store.form.forgetAnthropicKey = !store.form.forgetAnthropicKey"
            >
              {{
                store.form.forgetAnthropicKey
                  ? t('settings.reasoning.keyKeep')
                  : t('settings.reasoning.keyForget')
              }}
            </button>
          </p>
          <div
            v-if="store.keyTestResult"
            class="test-result"
            :class="store.keyTestResult.reachable ? 'ok' : 'fail'"
            data-e2e="reasoning-config-anthropic-test-result"
          >
            <template v-if="store.keyTestResult.reachable">
              {{
                t('settings.reasoning.keyTestOk', {
                  model: store.keyTestResult.models[0] ?? store.form.anthropicModel,
                })
              }}
            </template>
            <template v-else>
              {{ store.keyTestResult.error ?? t('settings.reasoning.keyTestFail') }}
            </template>
          </div>
        </div>

        <div class="setting-group">
          <label for="reasoning-anthropic-model" class="ui-label setting-label">
            {{ t('settings.reasoning.model') }}
            <span
              v-if="store.view.sources.anthropicModel === 'db'"
              class="ui-chip ui-chip--label ui-chip--accent"
              >db</span
            >
          </label>
          <select
            id="reasoning-anthropic-model"
            v-model="store.form.anthropicModel"
            class="ui-select mono-field"
            :disabled="store.view.readOnly"
            data-e2e="reasoning-config-anthropic-model"
          >
            <option v-for="model in claudeModels" :key="model" :value="model">{{ model }}</option>
          </select>
        </div>
      </template>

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
import { computed, onMounted } from 'vue'
import { useAdminConfigStore } from '../store'
import { ANTHROPIC_MODELS, MAX_ITERATIONS_MAX, MAX_ITERATIONS_MIN } from '../types'
import { useI18n } from '../../../shared/i18n'

const store = useAdminConfigStore()
const { t } = useI18n()

// Installed models drive a select after a successful probe; the current value
// stays selectable even when the host doesn't list it (so opening the select
// can never silently change a saved config).
const modelOptions = computed<string[]>(() => {
  if (!store.testResult?.reachable || !store.testResult.models.length) return []
  const models = store.testResult.models
  return models.includes(store.form.modelId) ? models : [store.form.modelId, ...models]
})

// The offered Claude models; a saved one outside the list stays selectable.
const claudeModels = computed<string[]>(() => {
  const current = store.form.anthropicModel
  return !current || ANTHROPIC_MODELS.includes(current)
    ? ANTHROPIC_MODELS
    : [current, ...ANTHROPIC_MODELS]
})

/** Where the key in effect comes from, in words; the key itself is never shown. */
const keyState = computed(() => {
  if (store.form.forgetAnthropicKey) return t('settings.reasoning.keyForgetting')
  const source = store.view?.anthropicKeySource
  if (source === 'db') return t('settings.reasoning.keySaved')
  if (source === 'env') return t('settings.reasoning.keyFromEnv')
  return t('settings.reasoning.keyNone')
})
const keyPlaceholder = computed(() =>
  store.view?.anthropicKeySource
    ? t('settings.reasoning.keyReplace')
    : t('settings.reasoning.keyPlaceholder'),
)
/** A key to check: the one typed, else the one in effect, unless it is being forgotten. */
const canTestKey = computed(
  () =>
    store.form.anthropicApiKey.trim() !== '' ||
    (Boolean(store.view?.anthropicKeySource) && !store.form.forgetAnthropicKey),
)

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

/* What leaves the machine: said in amber, it is a choice to make knowingly. */
.notice--out {
  margin: 0;
  border-color: transparent;
  background: var(--warning-muted);
  color: var(--text);
  line-height: 1.5;
}

.key-state {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 6px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.key-forget {
  padding: 0;
  border: 0;
  background: none;
  color: var(--accent-text);
  cursor: pointer;
  font: inherit;
  text-decoration: underline;
}

.key-forget:focus-visible {
  outline: none;
  border-radius: 4px;
  box-shadow: var(--focus-ring);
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
