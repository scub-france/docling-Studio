<template>
  <!-- Said before the key is typed: with a hosted model, what Ask reads leaves the machine. -->
  <p class="out-notice" :data-e2e="`reasoning-config-${provider}-notice`">
    {{ t('settings.reasoning.remoteNotice', { company: recipient }) }}
  </p>

  <!-- A server of one's own: its address first, the rest is checked there. -->
  <div v-if="provider === 'custom'" class="field">
    <label for="reasoning-custom-url" class="ui-label field-label">
      {{ t('settings.reasoning.customUrl') }}
      <span
        v-if="store.view?.sources.customBaseUrl === 'db'"
        class="ui-chip ui-chip--label ui-chip--accent"
        >db</span
      >
    </label>
    <input
      id="reasoning-custom-url"
      v-model="store.form.customBaseUrl"
      class="ui-input mono-field"
      type="url"
      spellcheck="false"
      placeholder="http://localhost:1234/v1"
      :disabled="readOnly"
      data-e2e="reasoning-config-custom-url"
    />
    <p class="key-state">{{ t('settings.reasoning.customUrlHint') }}</p>
  </div>

  <div class="field">
    <div class="field-head">
      <label :for="`reasoning-${provider}-key`" class="ui-label field-label">
        {{
          info.keyOptional ? t('settings.reasoning.apiKeyOptional') : t('settings.reasoning.apiKey')
        }}
        <span v-if="keySource === 'db'" class="ui-chip ui-chip--label ui-chip--accent">db</span>
      </label>
      <a
        v-if="info.keyUrl"
        class="key-link"
        :href="info.keyUrl"
        target="_blank"
        rel="noopener noreferrer"
        :data-e2e="`reasoning-config-${provider}-key-link`"
      >
        {{ t('settings.reasoning.getKey') }}
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8" /></svg>
      </a>
    </div>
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
    <!-- Known models are suggested; any other the account offers can be typed. -->
    <input
      :id="`reasoning-${provider}-model`"
      v-model="store.form.models[provider]"
      class="ui-input mono-field"
      type="text"
      spellcheck="false"
      autocomplete="off"
      :list="info.models.length ? `reasoning-${provider}-models` : undefined"
      :placeholder="provider === 'custom' ? t('settings.reasoning.customModel') : undefined"
      :disabled="readOnly"
      :data-e2e="`reasoning-config-${provider}-model`"
    />
    <datalist v-if="info.models.length" :id="`reasoning-${provider}-models`">
      <option v-for="option in info.models" :key="option" :value="option" />
    </datalist>
  </div>
</template>

<script setup lang="ts">
/**
 * What a hosted provider needs to write Ask's answers (#464, #468): its API
 * key, a way to check it, the model, and for a server of one's own its
 * address. The key is write-only: the panel says where the one in effect
 * comes from, never what it is.
 */
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { hostOf, providerInfo } from '../providers'
import { useAdminConfigStore } from '../store'
import type { HostedProvider } from '../types'

const props = defineProps<{ provider: HostedProvider }>()

const store = useAdminConfigStore()
const { t } = useI18n()

const info = computed(() => providerInfo(props.provider))
/** Who the passages go to: the company, or the host of a server of one's own. */
const recipient = computed(
  () =>
    info.value.company ??
    hostOf(store.form.customBaseUrl) ??
    t('settings.reasoning.customRecipient'),
)
const readOnly = computed(() => store.view?.readOnly ?? true)
const model = computed(() => store.form.models[props.provider])
const result = computed(() => store.keyTestResults[props.provider])
const keySource = computed(() => store.view?.hosted?.[props.provider]?.keySource ?? null)
const modelSource = computed(() => store.view?.hosted?.[props.provider]?.modelSource)

/** Where the key in effect comes from, in words; the key itself is never shown. */
const keyState = computed(() => {
  if (store.form.forgetKeys[props.provider]) return t('settings.reasoning.keyForgetting')
  if (keySource.value === 'db') return t('settings.reasoning.keySaved')
  if (keySource.value === 'env' && info.value.keyVariable)
    return t('settings.reasoning.keyFromEnv', { variable: info.value.keyVariable })
  if (info.value.keyOptional) return t('settings.reasoning.keyNoneOptional')
  return t('settings.reasoning.keyNone')
})
/**
 * Something to check: a key typed, else the one in effect unless it is being
 * forgotten. A server of one's own is checked with or without a key, once it
 * has an address and a model.
 */
const canTest = computed(() => {
  if (info.value.keyOptional)
    return store.form.customBaseUrl.trim() !== '' && model.value.trim() !== ''
  return (
    store.form.apiKeys[props.provider].trim() !== '' ||
    (Boolean(keySource.value) && !store.form.forgetKeys[props.provider])
  )
})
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

.field-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.key-link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  color: var(--accent-text);
  font-size: 12px;
  text-decoration: none;
}

.key-link:hover {
  text-decoration: underline;
}

.key-link:focus-visible {
  outline: none;
  border-radius: 4px;
  box-shadow: var(--focus-ring);
}

.key-link svg {
  width: 12px;
  height: 12px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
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
