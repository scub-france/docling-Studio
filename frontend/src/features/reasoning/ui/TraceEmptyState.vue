<template>
  <div class="ui-empty empty" :data-e2e="dataE2e">
    <div class="ui-empty__icon empty-badge" aria-hidden="true">{{ badge }}</div>
    <div class="ui-empty__title empty-title">{{ title }}</div>
    <div v-if="subtitle" class="empty-sub">{{ subtitle }}</div>
    <ol v-if="onboarding" class="empty-steps">
      <li class="ui-chip" :class="{ 'ui-chip--success': docLoaded }">
        <b>1</b> {{ stepLoad }}
        <svg v-if="docLoaded" class="step-check" viewBox="0 0 24 24" aria-hidden="true">
          <path d="m5 12.5 4.5 4.5L19 7.5" />
        </svg>
      </li>
      <li class="ui-chip"><b>2</b> {{ stepAsk }}</li>
      <li class="ui-chip ui-chip--accent" aria-current="step"><b>3</b> {{ stepInspect }}</li>
    </ol>
  </div>
</template>

<script setup lang="ts">
/**
 * Numbered-badge onboarding panel — shared by the trace timeline (badge "3" +
 * the ①②③ onboarding strip) and the Ask conversation (badge "2" + a sub-line).
 * Purely presentational; the parent owns the i18n strings.
 */
withDefaults(
  defineProps<{
    badge: string
    title: string
    subtitle?: string
    onboarding?: boolean
    docLoaded?: boolean
    stepLoad?: string
    stepAsk?: string
    stepInspect?: string
    dataE2e?: string
  }>(),
  { onboarding: false, docLoaded: false },
)
</script>

<style scoped>
/* Fills its column or strip and centres itself; tighter than a page's empty
   state because it lives in a drawer or under the stage. */
.empty {
  flex: 1;
  justify-content: center;
  padding: 28px 20px;
}

/* The shared round badge, smaller and in the accent: it carries a step mark. */
.empty-badge {
  width: 32px;
  height: 32px;
  background: var(--accent-muted);
  color: var(--accent-text);
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 600;
}

.empty-title {
  max-width: 320px;
  font-size: 13.5px;
  line-height: 1.4;
}

.empty-sub {
  max-width: 320px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.55;
}

.empty-steps {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 4px;
  list-style: none;
}

.empty-steps b {
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
}

.step-check {
  width: 13px;
  height: 13px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
</style>
