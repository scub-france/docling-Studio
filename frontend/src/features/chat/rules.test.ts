import { describe, expect, it } from 'vitest'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'

/** Every source file of the feature, tests left out. */
const SOURCES = Object.fromEntries(
  Object.entries(
    import.meta.glob<string>('./**/*.{ts,vue}', { query: '?raw', import: 'default', eager: true }),
  ).filter(([path]) => !path.endsWith('.test.ts')),
)

describe('the rules Chat is held to', () => {
  it('reads its sources', () => {
    expect(Object.keys(SOURCES)).toContain('./ui/ChatAnswer.vue')
    expect(Object.keys(SOURCES).length).toBeGreaterThan(20)
  })

  it('never renders text as markup', () => {
    const offenders = Object.entries(SOURCES)
      .filter(([, source]) => /v-html|innerHTML|insertAdjacentHTML/.test(source))
      .map(([path]) => path)
    expect(offenders).toEqual([])
  })

  it('reaches Ask and the analysis editor through their barrels only', () => {
    const deep = /from\s+['"][^'"]*(?:features\/|\.\.\/)(?:ask|analysis-editor)\/[^'"]+['"]/
    const offenders = Object.entries(SOURCES)
      .filter(([, source]) => deep.test(source))
      .map(([path]) => path)
    expect(offenders).toEqual([])
    expect(SOURCES['./colours.ts']).toContain("from '@/features/ask'")
    expect(SOURCES['./ui/ChatPage.vue']).toContain("from '@/features/ask'")
  })

  it('never reads the store of Ask', () => {
    const offenders = Object.entries(SOURCES)
      .filter(([, source]) => source.includes('useAskStore'))
      .map(([path]) => path)
    expect(offenders).toEqual([])
  })
})

describe('the words of Chat', () => {
  const all = Object.values(SOURCES).join('\n')
  /** Keys written out, and the `.one` / `.many` forms of those counted with `plural`. */
  const written = [...all.matchAll(/\bt\(\s*'(chat\.[\w.]+)'/g)].map((match) => match[1])
  const ternaries = [...all.matchAll(/'(chat\.[\w.]+)'/g)].map((match) => match[1])
  const counted = [...all.matchAll(/plural\(\s*'(chat\.[\w.]+)'/g)].flatMap((match) => [
    `${match[1]}.one`,
    `${match[1]}.many`,
  ])
  const pluralBases = new Set(counted.map((key) => key.replace(/\.(one|many)$/, '')))
  /** Keys built from a value the server sends. */
  const built = [
    ...['unreadable', 'load_failed', 'no_card'].map((reason) => `chat.skipped.${reason}`),
    ...[
      'model_unavailable',
      'model_empty',
      'deadline_exceeded',
      'ranker_failed',
      'nothing_readable',
      'internal',
    ].map((code) => `chat.failure.${code}`),
    ...['no_document', 'none_analysed', 'preparing', 'tag_gone', 'document_gone'].map(
      (reason) => `chat.refusal.perimeter_empty.${reason}`,
    ),
    ...['conversation_full', 'question_invalid', 'turn_running', 'chat_off'].map(
      (code) => `chat.refusal.${code}`,
    ),
    'nav.chat',
  ]
  const keys = [
    ...new Set([
      ...written,
      ...ternaries.filter((key) => !pluralBases.has(key)),
      ...counted,
      ...built,
    ]),
  ].filter((key) => !key.endsWith('.'))

  it('finds the keys the feature uses', () => {
    expect(keys.length).toBeGreaterThan(100)
    expect(keys).toContain('chat.documents.many')
    expect(keys).toContain('chat.perimeter.library')
  })

  it.each(['fr', 'en'] as const)('are all written in %s', (locale) => {
    appLocale.value = locale
    const { t } = useI18n()
    expect(keys.filter((key) => t(key) === key)).toEqual([])
    appLocale.value = 'fr'
  })

  it('are not the French ones served again in English', () => {
    const { t } = useI18n()
    const same = keys.filter((key) => {
      appLocale.value = 'fr'
      const fr = t(key)
      appLocale.value = 'en'
      const en = t(key)
      return fr === en
    })
    appLocale.value = 'fr'
    // Words the two languages share: "Conversations", "Tags", "Passage", "p. {n}", "OCR, {score}"…
    expect(same.length).toBeLessThan(24)
  })
})
