<template>
  <!-- eslint-disable-next-line vue/no-v-html -- sanitized by DOMPurify -->
  <div class="markdown-viewer" v-html="rendered" />
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { useI18n } from '../i18n'

const props = defineProps({ content: String })
const { t } = useI18n()

const rendered = computed(() => {
  if (!props.content) return `<p class="empty">${t('results.noMarkdown')}</p>`
  // marked emits bare `<table>` blocks. Wrap each one in a scroll
  // container so wide tables scroll horizontally inside narrow panels
  // instead of squashing or overflowing the layout. Wrapping happens
  // before sanitize so DOMPurify still validates the final markup.
  const html = (marked.parse(props.content) as string)
    .replace(/<table>/g, '<div class="md-table"><table>')
    .replace(/<\/table>/g, '</table></div>')
  return DOMPurify.sanitize(html)
})
</script>

<style scoped>
/* Rendered Markdown: comfortable reading size and rhythm, code in mono on a
   well, tables ruled with hairlines. */
.markdown-viewer {
  color: var(--text);
  font-size: 14px;
  line-height: 1.7;
  overflow-wrap: break-word;
}

.markdown-viewer > :deep(:first-child) {
  margin-top: 0;
}

.markdown-viewer > :deep(:last-child) {
  margin-bottom: 0;
}

.markdown-viewer :deep(h1),
.markdown-viewer :deep(h2),
.markdown-viewer :deep(h3),
.markdown-viewer :deep(h4) {
  margin: 1.6em 0 0.6em;
  color: var(--text);
  font-weight: 600;
  letter-spacing: -0.012em;
  line-height: 1.3;
}

.markdown-viewer :deep(h1) {
  font-size: 22px;
}
.markdown-viewer :deep(h2) {
  font-size: 18px;
}
.markdown-viewer :deep(h3) {
  font-size: 15px;
}
.markdown-viewer :deep(h4) {
  font-size: 14px;
}

.markdown-viewer :deep(p) {
  margin: 0.7em 0;
}

.markdown-viewer :deep(ul),
.markdown-viewer :deep(ol) {
  margin: 0.7em 0;
  padding-left: 1.4em;
}

.markdown-viewer :deep(li + li) {
  margin-top: 0.25em;
}

.markdown-viewer :deep(a) {
  color: var(--accent-text);
  text-underline-offset: 2px;
}

.markdown-viewer :deep(blockquote) {
  margin: 1em 0;
  padding: 2px 0 2px 14px;
  border-left: 2px solid var(--border-light);
  color: var(--text-secondary);
}

.markdown-viewer :deep(hr) {
  margin: 1.4em 0;
  border: 0;
  border-top: 1px solid var(--border);
}

.markdown-viewer :deep(code) {
  padding: 1px 5px;
  border-radius: 5px;
  background: var(--bg-elevated);
  font-family: var(--font-mono);
  font-size: 0.86em;
}

.markdown-viewer :deep(pre) {
  margin: 1em 0;
  padding: 12px 14px;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  line-height: 1.6;
}

.markdown-viewer :deep(pre code) {
  padding: 0;
  background: none;
  font-size: 12px;
}

/* Tables: framed, horizontally scrollable, rows ruled with hairlines. The
   `.md-table` wrapper is injected around every `<table>` in `rendered`. */
.markdown-viewer :deep(.md-table) {
  margin: 1em 0;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-surface);
}

.markdown-viewer :deep(table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
  line-height: 1.5;
}

.markdown-viewer :deep(thead th) {
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

.markdown-viewer :deep(tbody td) {
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
  color: var(--text);
  text-align: left;
  vertical-align: top;
}

.markdown-viewer :deep(tbody tr:last-child td) {
  border-bottom: 0;
}

.markdown-viewer :deep(tbody tr) {
  transition: background-color var(--transition);
}

.markdown-viewer :deep(tbody tr:hover) {
  background: var(--bg-elevated);
}

.markdown-viewer :deep(img) {
  max-width: 100%;
  border-radius: var(--radius-sm);
}

.markdown-viewer :deep(.empty) {
  padding: 40px;
  color: var(--text-muted);
  text-align: center;
}

@media (prefers-reduced-motion: reduce) {
  .markdown-viewer :deep(tbody tr) {
    transition: none;
  }
}
</style>
