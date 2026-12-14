<template>
  <!-- A PDF page in 3D: a beam scans it and each element lifts off in its
       box, in the colours the page view uses. Decoration: said once, in words. -->
  <div class="scene" role="img" :aria-label="t('home.sceneLabel')">
    <div class="sheet">
      <div class="print print-title">Report</div>
      <div class="print print-lines print-text" />
      <div class="print print-picture" />
      <div class="print print-lines print-list" />
      <div class="print print-formula">E = m c²</div>
      <div class="print print-table" />
      <div
        v-for="element in ELEMENTS"
        :key="element.label"
        class="element"
        :style="{
          '--color': getElementColor(element.label),
          '--lift': `${element.lift}px`,
          '--delay': `${element.delay}s`,
          left: `${element.box[0]}px`,
          top: `${element.box[1]}px`,
          width: `${element.box[2]}px`,
          height: `${element.box[3]}px`,
        }"
      >
        <span class="element-label">{{ element.label }}</span>
      </div>
      <div class="beam" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { getElementColor } from '../shared/elementColors'
import { useI18n } from '../shared/i18n'

const { t } = useI18n()

// box: left, top, width, height on the 300 x 400 sheet. The lift grows down
// the page, so that no element hides the label of the next; the delay is
// when the beam reaches it.
const ELEMENTS = [
  { label: 'title', box: [18, 24, 264, 46], lift: 26, delay: 0.3 },
  { label: 'text', box: [18, 80, 264, 62], lift: 44, delay: 0.75 },
  { label: 'picture', box: [18, 154, 130, 102], lift: 62, delay: 1.3 },
  { label: 'list', box: [162, 154, 120, 102], lift: 76, delay: 1.4 },
  { label: 'formula', box: [18, 266, 264, 34], lift: 92, delay: 2 },
  { label: 'table', box: [18, 308, 264, 76], lift: 112, delay: 2.4 },
] as const
</script>

<style scoped>
.scene {
  display: grid;
  height: 480px;
  place-items: center;
  perspective: 1500px;
}

/* Paper keeps its colours in both themes: it is a page, not a surface. */
.sheet {
  position: relative;
  width: 300px;
  height: 400px;
  border-radius: 3px;
  background: var(--paper);
  box-shadow: var(--shadow-page);
  transform: rotateX(56deg) rotateZ(-34deg);
  transform-style: preserve-3d;
}

.print {
  position: absolute;
  left: 26px;
  width: 248px;
}
.print-title {
  top: 30px;
  color: var(--on-bright);
  font-size: 30px;
  font-weight: 800;
  letter-spacing: -0.03em;
}
.print-lines {
  background: repeating-linear-gradient(var(--print-text) 0 4px, transparent 4px 11px);
}
.print-text {
  top: 88px;
  height: 48px;
}
.print-picture {
  top: 162px;
  width: 114px;
  height: 86px;
  border-radius: 3px;
  background: linear-gradient(
    160deg,
    var(--print-figure-light) 0 46%,
    var(--print-figure-mid) 46% 70%,
    var(--print-figure-dark) 70%
  );
}
.print-list {
  top: 166px;
  left: 172px;
  width: 102px;
  height: 78px;
}
.print-formula {
  top: 271px;
  color: var(--print-formula);
  font:
    italic 500 17px Georgia,
    serif;
  text-align: center;
}
.print-table {
  top: 316px;
  height: 60px;
  border: 1px solid var(--print-rule);
  background:
    repeating-linear-gradient(transparent 0 14px, var(--print-rule) 14px 15px),
    repeating-linear-gradient(90deg, transparent 0 61px, var(--print-rule) 61px 62px);
}

.element {
  position: absolute;
  box-sizing: border-box;
  border: 1.5px solid var(--color);
  border-radius: 4px;
  background: color-mix(in srgb, var(--color) 16%, transparent);
  animation: lift 9s var(--delay) infinite both var(--ease-out);
}
.element-label {
  position: absolute;
  top: -17px;
  left: -1.5px;
  padding: 1px 6px;
  border-radius: 3px 3px 0 0;
  background: var(--color);
  color: var(--on-bright);
  font: 600 11px/14px var(--font-mono);
}

.beam {
  position: absolute;
  right: -10px;
  left: -10px;
  height: 3px;
  margin-top: -1px;
  background: var(--accent);
  box-shadow: 0 0 18px 4px rgba(249, 115, 22, 0.55);
  transform: translateZ(2px);
  animation: beam 9s infinite linear;
}

@keyframes lift {
  0% {
    opacity: 0;
    transform: translateZ(0);
  }
  7%,
  84% {
    opacity: 1;
    transform: translateZ(var(--lift));
  }
  94%,
  100% {
    opacity: 0;
    transform: translateZ(0);
  }
}

@keyframes beam {
  0% {
    top: 0;
    opacity: 0;
  }
  3% {
    opacity: 1;
  }
  30% {
    top: 100%;
    opacity: 1;
  }
  34%,
  100% {
    top: 100%;
    opacity: 0;
  }
}

/* Still: the elements stay lifted, the beam is gone. */
@media (prefers-reduced-motion: reduce) {
  .element {
    animation: none;
    transform: translateZ(var(--lift));
  }
  .beam {
    display: none;
  }
}

@media (max-width: 720px) {
  .scene {
    height: 380px;
  }
  .sheet {
    scale: 0.78;
  }
}
</style>
