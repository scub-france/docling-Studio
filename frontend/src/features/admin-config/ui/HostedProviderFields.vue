<template>
  <!-- Said before the key is typed: with a hosted model, what Ask reads leaves the machine. -->
  <p class="out-notice" :data-e2e="`reasoning-config-${provider}-notice`">
    {{ t('settings.reasoning.remoteNotice', { company }) }}
  </p>

  <div class="field">
    <label :for="`reasoning-${provider}-key`" class="ui-label field-label">
      {{ t('settings.reasoning.apiKey') }}
      <span v-if="keySource === 'db'" class="ui-chip ui-chip--label ui-chip--accent">db</span>
    </label>
    <div class="field-row">
      <!-- Write-only: the saved key is never sent back to the page. -->
      <input
        :id="`reasoning-${provider}-key`"
        v-model="store.form.apiKeys[provider]"
        class="ui-input mono-field"
        type="password"
        autocomplete="new-password"
        spellcheck="false"
        :placeholder="
          keySource ? t('settings.reasoning.keyReplace') : t('settings.reasoning.keyPlaceholder')
        "
        :disabled="readOnly || store.form.forgetKeys[provider]"
        :data-e2e="`reasoning-config-${provider}-key`"
      />
      <button
        type="button"
        class="ui-btn"
        :disabled="readOnly || store.keyTesting !== null || !canTest"
        :data-e2e="`reasoning-config-${provider}-test`"
        @click="store.testKey(provider)"
      >
        {{
          store.keyTesting === provider
            ? t('settings.reasoning.testing')
            : t('settings.reasoning.testKey')
        }}
      </button>
    </div>
    <p class="key-state" :data-e2e="`reasoning-config-${provider}-key-state`">
      {{ keyState }}
      <button
        v-if="keySource === 'db' && !readOnly"
        type="button"
        class="key-forget"
        :data-e2e="`reasoning-config-${provider}-forget`"
        @click="store.form.forgetKeys[provider] = !store.form.forgetKeys[provider]"
      >
        {{
          store.form.forgetKeys[provider]
            ? t('settings.reasoning.keyKeep')
            : t('settings.reasoning.keyForget')
        }}
      </button>
    </p>
    <div
      v-if="result"
      class="test-result"
      :class="result.reachable ? 'ok' : 'fail'"
      :data-e2e="`reasoning-config-${provider}-test-result`"
    >
      <template v-if="result.reachable">
        {{ t('settings.reasoning.keyTestOk', { model: result.models[0] ?? model }) }}
      </template>
      <template v-else>{{ result.error ?? t('settings.reasoning.keyTestFail') }}</template>
    </div>
  </div>

  <div class="field">
    <label :for="`reasoning-${provider}-model`" class="ui-label field-label">
      {{ t('settings.reasoning.model') }}
      <span v-if="modelSource === 'db'" class="ui-chip ui-chip--label ui-chip--accent">db</span>
    </label>
    <!-- Claude's models are few and known; OpenAI's depend on the account. -->
    <select
      v-if="provider === 'anthropic'"
      :id="`reasoning-${provider}-model`"
      v-model="store.form.models[provider]"
      class="ui-select mono-field"
      :disabled="readOnly"
      :data-e2e="`reasoning-config-${provider}-model`"
    >
      <option v-for="option in claudeModels" :key="option" :value="option">{{ option }}</option>
    </select>
    <input
      v-else
      :id="`reasoning-${provider}-model`"
      v-model="store.form.models[provider]"
      class="ui-input mono-field"
      type="text"
      spellcheck="false"
      :disabled="readOnly"
      :data-e2e="`reasoning-config-${provider}-model`"
    />
  </div>
</template>

<script setup lang="ts">
/**
 * What a hosted provider needs to write Ask's answers (#464): its API key,
 * a way to check it, and the model. The key is write-only: the panel says
 * where the one in effect comes from, never what it is.
 */
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { useAdminConfigStore } from '../store'
import { ANTHROPIC_MODELS, type HostedProvider } from '../types'

const props = defineProps<{ provider: HostedProvider }>()

const store = useAdminConfigStore()
const { t } = useI18n()

const COMPANY: Record<HostedProvider, string> = { anthropic: 'Anthropic', openai: 'OpenAI' }
const KEY_VARIABLE: Record<HostedProvider, string> = {
  anthropic: 'ANTHROPIC_API_KEY',
  openai: 'OPENAI_API_KEY',
}

const company = computed(() => COMPANY[props.provider])
const readOnly = computed(() => store.view?.readOnly ?? true)
const model = computed(() => store.form.models[props.provider])
const result = computed(() => store.keyTestResults[props.provider])
const keySource = computed(() =>
  props.provider === 'anthropic' ? store.view?.anthropicKeySource : store.view?.openaiKeySource,
)
const modelSource = computed(() =>
  props.provider === 'anthropic'
    ? store.view?.sources.anthropicModel
    : store.view?.sources.openaiModel,
)

// The offered Claude models; a saved one outside the list stays selectable.
const claudeModels = computed<string[]>(() =>
  !model.value || ANTHROPIC_MODELS.includes(model.value)
    ? ANTHROPIC_MODELS
    : [model.value, ...ANTHROPIC_MODELS],
)

/** Where the key in effect comes from, in words; the key itself is never shown. */
const keyState = computed(() => {
  if (store.form.forgetKeys[props.provider]) return t('settings.reasoning.keyForgetting')
  if (keySource.value === 'db') return t('settings.reasoning.keySaved')
  if (keySource.value === 'env')
    return t('settings.reasoning.keyFromEnv', { variable: KEY_VARIABLE[props.provider] })
  return t('settings.reasoning.keyNone')
})
/** A key to check: the one typed, else the one in effect, unless it is being forgotten. */
const canTest = computed(
  () =>
    store.form.apiKeys[props.provider].trim() !== '' ||
    (Boolean(keySource.value) && !store.form.forgetKeys[props.provider]),
)
</script>

<style scoped>
/* What leaves the machine: said in amber, it is a choice to make knowingly. */
.out-notice {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius);
  background: var(--warning-muted);
  color: var(--text);
  font-size: 13px;
  line-height: 1.5;
}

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
</style>
