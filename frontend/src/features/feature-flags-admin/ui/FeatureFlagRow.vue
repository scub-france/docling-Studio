<template>
  <div
    class="flag-row"
    :class="{
      'flag-row--overridden': hasScopeOverride,
      'flag-row--blocked': blocked,
    }"
    :data-e2e="`flag-row-${entry.key}`"
  >
    <div class="flag-meta">
      <div class="flag-header-line">
        <code class="flag-key">{{ entry.key }}</code>
        <span v-if="entry.legacyEnvVar" class="env-tag">{{ entry.legacyEnvVar }}</span>
        <span
          class="source-pill"
          :class="`source-pill--${entry.configuredSource}`"
          :data-e2e="`flag-source-${entry.key}`"
        >
          {{ t(`flagAdmin.source.${entry.configuredSource}`) }}
        </span>
        <span
          v-if="lifecycle !== 'permanent'"
          class="lifecycle-pill"
          :class="`lifecycle-pill--${lifecycle}`"
          :data-e2e="`flag-lifecycle-${entry.key}`"
        >
          {{ lifecycleLabel }}
        </span>
      </div>

      <p class="flag-description">{{ entry.description }}</p>

      <p
        v-if="lifecycle !== 'permanent' && entry.lifecycleNote"
        class="flag-lifecycle-note"
        :class="`flag-lifecycle-note--${lifecycle}`"
        :data-e2e="`flag-lifecycle-note-${entry.key}`"
      >
        {{ entry.lifecycleNote }}
      </p>

      <div
        v-if="
          entry.preconditions.length > 0 ||
          entry.requiredCapability ||
          blocked ||
          otherOverrideBadges.length > 0 ||
          entry.blastRadius
        "
        class="flag-badges"
      >
        <span
          v-for="pre in entry.preconditions"
          :key="pre.flag"
          class="meta-chip"
          :class="{
            'meta-chip--warn':
              entry.effectiveReason === 'PRECONDITION_FAILED' && entry.blockedBy === pre.flag,
          }"
        >
          {{ t('flagAdmin.requires', { flag: pre.flag, val: String(pre.equals) }) }}
        </span>

        <span
          v-if="entry.requiredCapability"
          class="meta-chip"
          :class="capabilityReady ? 'meta-chip--ok' : 'meta-chip--warn'"
        >
          <span class="meta-dot" :class="capabilityReady ? 'meta-dot--ok' : 'meta-dot--warn'" />
          {{ t('flagAdmin.capability', { cap: entry.requiredCapability }) }}
        </span>

        <span
          v-if="blocked && entry.blockedBy"
          class="meta-chip meta-chip--blocked"
          :data-e2e="`flag-blocked-${entry.key}`"
        >
          {{
            entry.effectiveReason === 'CAPABILITY_UNAVAILABLE'
              ? t('flagAdmin.blockedByCapability', { dep: entry.blockedBy })
              : t('flagAdmin.blockedByPrecondition', { dep: entry.blockedBy })
          }}
        </span>

        <span v-for="badge in otherOverrideBadges" :key="badge" class="meta-chip meta-chip--subtle">
          {{ badge }}
        </span>

        <div v-if="entry.blastRadius" class="blast-wrap">
          <button
            type="button"
            class="meta-chip blast-chip"
            :class="{
              'meta-chip--unused': isUnusedLegacy,
              'blast-chip--active': blastOpen,
            }"
            :aria-expanded="blastOpen"
            :title="blastTooltip"
            :data-e2e="`flag-blast-${entry.key}`"
            @click="toggleBlastPinned"
            @mouseenter="blastHovered = true"
            @mouseleave="blastHovered = false"
            @focus="blastHovered = true"
            @blur="blastHovered = false"
          >
            {{ blastChipLabel }}
          </button>

          <div
            v-if="blastOpen"
            class="blast-popover"
            role="region"
            :aria-label="t('flagAdmin.blastRadius.consumersHeading')"
            :data-e2e="`flag-blast-popover-${entry.key}`"
          >
            <p class="blast-popover-summary">{{ blastSummaryText }}</p>
            <p v-if="entry.blastRadius.consumerFiles.length === 0" class="blast-popover-empty">
              {{ t('flagAdmin.blastRadius.noConsumersDetail') }}
            </p>
            <ul v-else class="blast-file-list">
              <li v-for="filePath in entry.blastRadius.consumerFiles" :key="filePath">
                <code>{{ filePath }}</code>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </div>

    <div class="flag-controls">
      <!-- Boolean toggle -->
      <div
        v-if="entry.valueType === 'boolean'"
        class="segmented"
        role="group"
        :aria-label="entry.key"
      >
        <button
          type="button"
          :class="{ active: entry.configuredValue === true }"
          :aria-pressed="entry.configuredValue === true"
          :disabled="controlsDisabled"
          :data-e2e="`flag-on-${entry.key}`"
          @click="handleBooleanChange(true)"
        >
          {{ t('flagAdmin.on') }}
        </button>
        <button
          type="button"
          :class="{ active: entry.configuredValue === false }"
          :aria-pressed="entry.configuredValue === false"
          :disabled="controlsDisabled"
          :data-e2e="`flag-off-${entry.key}`"
          @click="handleBooleanChange(false)"
        >
          {{ t('flagAdmin.off') }}
        </button>
      </div>

      <!-- Enumerated string selector -->
      <div
        v-else-if="
          entry.valueType === 'string' && entry.allowedValues && entry.allowedValues.length > 0
        "
        class="segmented"
        role="group"
        :aria-label="entry.key"
      >
        <button
          v-for="option in entry.allowedValues"
          :key="option"
          type="button"
          :class="{ active: entry.configuredValue === option }"
          :aria-pressed="entry.configuredValue === option"
          :disabled="controlsDisabled"
          :data-e2e="`flag-opt-${entry.key}-${option}`"
          @click="handleEnumChange(option)"
        >
          {{ option }}
        </button>
      </div>

      <!-- Integer / Float numeric input -->
      <form
        v-else-if="entry.valueType === 'integer' || entry.valueType === 'float'"
        class="scalar-form"
        @submit.prevent="handleNumericSubmit"
      >
        <div class="input-wrap">
          <input
            v-model="draftNumber"
            class="scalar-input"
            type="number"
            :step="entry.valueType === 'integer' ? 1 : 'any'"
            :min="entry.minValue ?? undefined"
            :max="entry.maxValue ?? undefined"
            :disabled="controlsDisabled"
            :aria-label="entry.key"
            :data-e2e="`flag-input-${entry.key}`"
          />
          <span v-if="unit" class="input-unit">{{ unit }}</span>
        </div>
        <button
          type="submit"
          class="apply-btn"
          :disabled="controlsDisabled || !numericDirty || !numericValid"
          :data-e2e="`flag-apply-${entry.key}`"
        >
          {{ saving ? t('flagAdmin.saving') : t('flagAdmin.apply') }}
        </button>
      </form>

      <!-- Free-form string input -->
      <form v-else class="scalar-form" @submit.prevent="handleStringSubmit">
        <input
          v-model="draftString"
          class="scalar-input scalar-input--text"
          type="text"
          :disabled="controlsDisabled"
          :aria-label="entry.key"
          :data-e2e="`flag-input-${entry.key}`"
        />
        <button
          type="submit"
          class="apply-btn"
          :disabled="controlsDisabled || !stringDirty"
          :data-e2e="`flag-apply-${entry.key}`"
        >
          {{ saving ? t('flagAdmin.saving') : t('flagAdmin.apply') }}
        </button>
      </form>

      <button
        v-if="hasScopeOverride"
        type="button"
        class="inherit-btn"
        :disabled="controlsDisabled"
        :title="t('flagAdmin.inheritTitle')"
        :data-e2e="`flag-clear-${entry.key}`"
        @click="$emit('clear', entry.key)"
      >
        {{ t('flagAdmin.inherit') }}
      </button>

      <span v-if="zeroUnlimited" class="hint-note">{{ t('flagAdmin.unlimitedHint') }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from '@/shared/i18n'
import { getFlagUnit, isFlagBlocked, isZeroUnlimited } from '../categories'
import type { FlagAdminEntry, FlagLifecycle, FlagValueScalar } from '../types'

const props = defineProps<{
  entry: FlagAdminEntry
  capabilities: Record<string, boolean>
  readOnly: boolean
  saving: boolean
  targetIncomplete: boolean
}>()

const emit = defineEmits<{
  save: [flagKey: string, value: FlagValueScalar]
  clear: [flagKey: string]
}>()

const { t } = useI18n()

const draftNumber = ref(String(props.entry.configuredValue))
const draftString = ref(String(props.entry.configuredValue))
const blastPinned = ref(false)
const blastHovered = ref(false)

watch(
  () => props.entry.configuredValue,
  (next) => {
    draftNumber.value = String(next)
    draftString.value = String(next)
  },
)

const hasScopeOverride = computed(() => props.entry.scopeOverrideValue !== null)
const blocked = computed(() => isFlagBlocked(props.entry))
const unit = computed(() => getFlagUnit(props.entry.key))
const zeroUnlimited = computed(() => isZeroUnlimited(props.entry.key))
const controlsDisabled = computed(() => props.readOnly || props.saving || props.targetIncomplete)
const lifecycle = computed<FlagLifecycle>(() => props.entry.lifecycle ?? 'permanent')
const lifecycleLabel = computed(() => {
  const version = props.entry.removeBy
  if (lifecycle.value === 'deprecated') {
    return version
      ? t('flagAdmin.lifecycle.deprecatedWithVersion', { version })
      : t('flagAdmin.lifecycle.deprecated')
  }
  if (lifecycle.value === 'migration') {
    return version
      ? t('flagAdmin.lifecycle.migrationWithVersion', { version })
      : t('flagAdmin.lifecycle.migration')
  }
  return ''
})

const blastOpen = computed(() => blastPinned.value || blastHovered.value)
const isUnusedLegacy = computed(
  () => lifecycle.value !== 'permanent' && (props.entry.blastRadius?.consumerCount ?? 0) === 0,
)
const blastChipLabel = computed(() => {
  const count = props.entry.blastRadius?.consumerCount ?? 0
  if (count === 0) return t('flagAdmin.blastRadius.zeroConsumers')
  if (count === 1) return t('flagAdmin.blastRadius.oneConsumer')
  return t('flagAdmin.blastRadius.manyConsumers', { n: count })
})
const blastSummaryText = computed(() => {
  const radius = props.entry.blastRadius
  if (!radius) return ''
  return t('flagAdmin.blastRadius.summary', {
    consumers: radius.consumerCount,
    plumbing: radius.plumbingCount,
    tests: radius.testCount,
  })
})
const blastTooltip = computed(() => {
  const radius = props.entry.blastRadius
  if (!radius) return ''
  if (radius.consumerFiles.length === 0) {
    return `${blastSummaryText.value} — ${t('flagAdmin.blastRadius.noConsumersDetail')}`
  }
  return `${blastSummaryText.value}: ${radius.consumerFiles.join(', ')}`
})

function toggleBlastPinned(): void {
  if (blastPinned.value) {
    blastPinned.value = false
    blastHovered.value = false
  } else {
    blastPinned.value = true
  }
}

const capabilityReady = computed(() => {
  if (!props.entry.requiredCapability) return true
  return Boolean(props.capabilities[props.entry.requiredCapability])
})

const otherOverrideBadges = computed(() => {
  const badges: string[] = []
  const counts = props.entry.overrideCounts
  if (counts.global > 0) {
    badges.push(t('flagAdmin.overrideCountGlobal'))
  }
  if (counts.org > 0) {
    badges.push(t('flagAdmin.overrideCountOrg', { n: counts.org }))
  }
  if (counts.user > 0) {
    badges.push(t('flagAdmin.overrideCountUser', { n: counts.user }))
  }
  return badges
})

const parsedNumber = computed<number | null>(() => {
  const raw = String(draftNumber.value).trim()
  if (raw === '') return null
  const num = Number(raw)
  if (!Number.isFinite(num)) return null
  if (props.entry.valueType === 'integer' && !Number.isInteger(num)) return null
  return num
})

const numericValid = computed(() => {
  const num = parsedNumber.value
  if (num === null) return false
  if (props.entry.minValue !== null && num < props.entry.minValue) return false
  if (props.entry.maxValue !== null && num > props.entry.maxValue) return false
  return true
})

const numericDirty = computed(() => {
  const num = parsedNumber.value
  if (num === null) return false
  return num !== props.entry.configuredValue || !hasScopeOverride.value
})

const stringDirty = computed(
  () => draftString.value !== String(props.entry.configuredValue) || !hasScopeOverride.value,
)

function handleBooleanChange(nextValue: boolean): void {
  if (controlsDisabled.value) return
  if (props.entry.configuredValue === nextValue && hasScopeOverride.value) return
  emit('save', props.entry.key, nextValue)
}

function handleEnumChange(option: string): void {
  if (controlsDisabled.value) return
  if (props.entry.configuredValue === option && hasScopeOverride.value) return
  emit('save', props.entry.key, option)
}

function handleNumericSubmit(): void {
  if (controlsDisabled.value || !numericValid.value || parsedNumber.value === null) return
  emit('save', props.entry.key, parsedNumber.value)
}

function handleStringSubmit(): void {
  if (controlsDisabled.value) return
  emit('save', props.entry.key, draftString.value)
}
</script>

<style scoped>
.flag-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  padding: 14px 16px;
  border-top: 1px solid var(--border);
  transition: background var(--transition);
}

.flag-row:first-child {
  border-top: none;
}

.flag-row:hover {
  background: var(--bg-hover);
}

.flag-row--overridden {
  background: color-mix(in srgb, var(--accent-muted) 42%, transparent);
}

.flag-row--overridden:hover {
  background: color-mix(in srgb, var(--accent-muted) 65%, transparent);
}

.flag-meta {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.flag-header-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.flag-key {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 13px;
  font-weight: 500;
  color: var(--text);
}

.env-tag {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  color: var(--text-muted);
  padding: 1px 6px;
  border-radius: 4px;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
}

.source-pill {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  border-radius: 999px;
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  font-weight: 500;
  border: 1px solid var(--border);
  color: var(--text-secondary);
  background: var(--bg-elevated);
}

.source-pill--user_db,
.source-pill--org_db,
.source-pill--global_db {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-muted);
}

.source-pill--rule {
  border-color: var(--info);
  color: var(--text);
  background: color-mix(in srgb, var(--info) 14%, var(--bg-elevated));
}

.lifecycle-pill {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 7px;
  border-radius: 999px;
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--text);
}

.lifecycle-pill--deprecated {
  border: 1px solid var(--warning);
  background: var(--warning-muted);
}

.lifecycle-pill--migration {
  border: 1px solid var(--info);
  background: color-mix(in srgb, var(--info) 14%, var(--bg-elevated));
}

.flag-description {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.45;
  max-width: 68ch;
}

.flag-lifecycle-note {
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.4;
  max-width: 68ch;
  padding-left: 8px;
  border-left: 2px solid var(--border-light);
}

.flag-lifecycle-note--deprecated {
  border-left-color: var(--warning);
}

.flag-lifecycle-note--migration {
  border-left-color: var(--info);
}

.flag-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}

.meta-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: var(--text-secondary);
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 4px;
  padding: 2px 7px;
  font-family: 'IBM Plex Mono', monospace;
}

.meta-chip--ok {
  color: var(--success);
  border-color: color-mix(in srgb, var(--success) 40%, var(--border));
}

.meta-chip--warn {
  color: var(--warning);
  border-color: color-mix(in srgb, var(--warning) 45%, var(--border));
  background: var(--warning-muted);
}

.meta-chip--blocked {
  color: var(--warning);
  border-color: var(--warning);
  background: var(--warning-muted);
  font-weight: 500;
}

.meta-chip--subtle {
  color: var(--text-secondary);
}

.meta-chip--unused {
  color: var(--text);
  border-color: var(--warning);
  background: var(--warning-muted);
  font-weight: 600;
}

.blast-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.blast-chip {
  cursor: pointer;
  transition:
    border-color var(--transition),
    background var(--transition),
    color var(--transition);
}

.blast-chip:hover,
.blast-chip--active {
  border-color: var(--accent);
  color: var(--text);
}

.blast-chip:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.blast-popover {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 30;
  min-width: 280px;
  max-width: min(520px, 82vw);
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-light);
  background: var(--bg-elevated);
  box-shadow: var(--shadow-lg);
  color: var(--text);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.blast-popover-summary {
  font-size: 12px;
  font-weight: 600;
  color: var(--text);
}

.blast-popover-empty {
  font-size: 12px;
  color: var(--text-secondary);
}

.blast-file-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 3px;
  max-height: 180px;
  overflow-y: auto;
}

.blast-file-list code {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  color: var(--text);
  word-break: break-all;
}

.meta-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}

.meta-dot--ok {
  background: var(--success);
}

.meta-dot--warn {
  background: var(--warning);
}

.flag-controls {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  flex-shrink: 0;
}

.segmented {
  height: 34px;
  display: inline-flex;
  gap: 2px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 3px;
}

.segmented button {
  min-width: 64px;
  height: 26px;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
  background: transparent;
  border: none;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all var(--transition);
}

.segmented button:hover:not(:disabled) {
  background: var(--bg-hover);
  color: var(--text);
}

.segmented button.active {
  background: var(--accent-muted);
  color: var(--accent);
  font-weight: 600;
}

.segmented button:focus-visible,
.apply-btn:focus-visible,
.inherit-btn:focus-visible,
.scalar-input:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.segmented button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.scalar-form {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.input-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.scalar-input {
  width: 112px;
  height: 34px;
  padding: 0 48px 0 10px;
  font-family: 'IBM Plex Mono', monospace;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  color: var(--text);
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
}

.scalar-input--text {
  width: 150px;
  padding: 0 10px;
}

.scalar-input:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.input-unit {
  position: absolute;
  right: 8px;
  font-size: 11px;
  font-family: 'IBM Plex Mono', monospace;
  color: var(--text-muted);
  pointer-events: none;
}

.apply-btn {
  height: 34px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 500;
  color: var(--on-accent);
  background: var(--accent);
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: background var(--transition);
}

.apply-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.apply-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.inherit-btn {
  height: 24px;
  padding: 0 8px;
  font-size: 11px;
  font-weight: 500;
  color: var(--text-secondary);
  background: transparent;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all var(--transition);
}

.inherit-btn:hover:not(:disabled) {
  color: var(--text);
  border-color: var(--accent);
}

.inherit-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.hint-note {
  font-size: 11px;
  color: var(--text-muted);
}

@media (max-width: 720px) {
  .flag-row {
    flex-direction: column;
    gap: 12px;
  }

  .flag-controls {
    width: 100%;
    align-items: flex-start;
  }
}
</style>
