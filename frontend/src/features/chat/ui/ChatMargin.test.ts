// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import type { ChatCitation } from '../citationTypes'
import { staleOf } from '../fixtures/stale'
import { turnOf } from '../fixtures/streams'
import { CLIP_DPI } from '../pageBinding'
import ChatMargin from './ChatMargin.vue'

const hook = (name: string) => `[data-e2e="${name}"]`
// A citation nothing doubts, of the contract; then, of the manual, one whose
// words the document does not hold and one whose sentence states a figure
// its passage does not hold, both read on a page whose OCR scored low.
const [SOLID] = turnOf('answer_two_documents').citations
const [WORDS, FIGURES] = turnOf('mismatch_and_figures').citations
// The documents of the golden files have no text layer, so their citations
// have no marks: one is given two here, as a PDF with text has.
const MARKED: ChatCitation = {
  ...SOLID,
  marks: [
    { page: 1, rect: [0.08, 0.3, 0.9, 0.32] },
    { page: 1, rect: [0.08, 0.33, 0.4, 0.35] },
  ],
}
const GONE: ChatCitation = {
  ...WORDS,
  anchorState: { state: 'gone', recheck: null },
  certainty: {
    level: 'uncertain',
    reasons: ['words_not_in_document', 'fragile_extraction', 'changed_since'],
  },
}
const EDITED: ChatCitation = { ...SOLID, anchorState: { state: 'edited', recheck: null } }

const mountMargin = (citations: ChatCitation[], focus: number | null = null) =>
  mount(ChatMargin, { props: { citations, focus, rechecking: false } })

describe('a clipping', () => {
  it('shows the piece of page, the sentence of the document, and where it comes from', () => {
    const clip = mountMargin([MARKED]).get(hook('chat-clip'))
    expect(clip.attributes('data-n')).toBe('1')
    expect(clip.attributes('data-certainty')).toBe('solid')
    const image = clip.get(`${hook('chat-clip-image')} img`)
    expect(image.attributes('src')).toBe(
      `/api/documents/doc-contract/preview?page=1&dpi=${CLIP_DPI}&format=webp`,
    )
    // The words pointed at are passed over on the page itself.
    expect(clip.findAll('.clip-stroke')).toHaveLength(2)
    expect(clip.get(hook('chat-clip-quote')).text()).toBe(
      'Either party ends the contract with a notice of sixty days.',
    )
    expect(clip.get(hook('chat-clip-where')).text()).toBe('D1 · Termination · p. 1')
  })

  it('frames the block of a citation the page holds no mark for', () => {
    const clip = mountMargin([SOLID]).get(hook('chat-clip'))
    expect(SOLID.marks).toEqual([])
    expect(clip.find(`${hook('chat-clip-image')} img`).exists()).toBe(true)
    expect(clip.findAll('.clip-stroke')).toHaveLength(0)
  })

  it('marks, in the sentence of the document, the words the model pointed with', () => {
    const wrapper = mountMargin([SOLID, WORDS, FIGURES])
    const [exact, mismatch, selected] = wrapper.findAll(hook('chat-clip'))
    expect(exact.get(hook('chat-clip-pointed')).text()).toBe(
      'Either party ends the contract with a notice of sixty days',
    )
    expect(exact.get(hook('chat-clip-pointed')).attributes('title')).toBeTruthy()
    expect(exact.get(hook('chat-clip-quote')).text()).toBe(SOLID.quote)
    // Words the document does not hold are never sent: nothing is marked.
    expect(mismatch.find(hook('chat-clip-pointed')).exists()).toBe(false)
    expect(mismatch.get(hook('chat-clip-quote')).text()).toBe(WORDS.quote)
    expect(selected.find(hook('chat-clip-pointed')).exists()).toBe(false)
    // The mark is explained once, in the head of the margin.
    expect(wrapper.find(hook('chat-key-pointed')).exists()).toBe(true)
    expect(mountMargin([WORDS, FIGURES]).find(hook('chat-key-pointed')).exists()).toBe(false)
  })

  it('says one line per link of the proof, each with its status', () => {
    const clips = mountMargin([SOLID, WORDS, FIGURES]).findAll(hook('chat-clip'))
    const statuses = clips.map((clip) =>
      ['passage', 'relation', 'extraction'].map((link) =>
        clip.get(hook(`chat-proof-${link}`)).attributes('data-status'),
      ),
    )
    expect(statuses).toEqual([
      ['exact', 'unmeasured', 'unmeasured'],
      ['mismatch', 'unmeasured', 'fragile'],
      ['selected', 'figure_mismatch', 'fragile'],
    ])
    for (const clip of clips) {
      for (const link of ['passage', 'relation', 'extraction']) {
        const line = clip.get(hook(`chat-proof-${link}`))
        expect(line.get('dt').text()).not.toBe('')
        expect(line.get('dd').text()).not.toBe('')
      }
    }
    expect(clips[2].get(hook('chat-proof-relation')).text()).toContain('30')
    expect(clips[2].get(hook('chat-proof-extraction')).text()).toContain('0.62')
  })

  it('says the relation was not checked for a citation of an answer that never ended', () => {
    const [stopped] = turnOf('cancelled_answer').citations
    const clip = mountMargin([stopped]).get(hook('chat-clip'))
    expect(clip.get(hook('chat-proof-relation')).attributes('data-status')).toBe('pending')
  })

  it('tells a citation to check by its shape and its words, and says why', () => {
    const clips = mountMargin([SOLID, FIGURES]).findAll(hook('chat-clip'))
    expect(clips[0].classes()).not.toContain('clip--uncertain')
    expect(clips[0].findAll(hook('chat-reason'))).toHaveLength(0)
    expect(clips[1].classes()).toContain('clip--uncertain')
    expect(clips[1].get('.clip-n').text()).toBe('2?')
    expect(clips[1].findAll(hook('chat-reason')).map((r) => r.attributes('data-reason'))).toEqual([
      'figure_mismatch',
      'fragile_extraction',
    ])
  })

  it('keeps the sentence and the title of a deleted document, without an image', () => {
    const clip = mountMargin([GONE]).get(hook('chat-clip'))
    expect(clip.find('img').exists()).toBe(false)
    expect(clip.find(hook('chat-clip-image')).exists()).toBe(false)
    expect(clip.get(hook('chat-clip-no-image')).text()).not.toBe('')
    expect(clip.get(hook('chat-clip-quote')).text()).toBe(GONE.quote)
    expect(clip.get(hook('chat-clip-where')).text()).toContain('2 Maintenance')
    expect(clip.get(hook('chat-anchor')).attributes('data-state')).toBe('gone')
  })

  it('falls back to the text when the image cannot be loaded', async () => {
    const clip = mountMargin([SOLID]).get(hook('chat-clip'))
    await clip.get('img').trigger('error')
    expect(clip.find('img').exists()).toBe(false)
    expect(clip.get(hook('chat-clip-quote')).text()).toBe(SOLID.quote)
  })

  it('says what became of the document since, and offers to look for the passage again', async () => {
    const wrapper = mountMargin([EDITED])
    const clip = wrapper.get(hook('chat-clip'))
    expect(clip.get(hook('chat-anchor')).attributes('data-state')).toBe('edited')
    expect(clip.get(hook('chat-anchor')).attributes('data-status')).toBe('edited')
    // Not re-checked: nothing says the passage changed, and it is not to check.
    expect(clip.attributes('data-certainty')).toBe('solid')
    await clip.get(hook('chat-recheck')).trigger('click')
    expect(wrapper.emitted('recheck')).toHaveLength(1)
    // Asking to look again is not unfolding the page.
    expect(wrapper.emitted('open')).toBeUndefined()
    expect(mountMargin([SOLID]).find(hook('chat-anchor')).exists()).toBe(false)
    expect(mountMargin([SOLID]).find(hook('chat-recheck')).exists()).toBe(false)
  })

  it('says so while the passage is looked for, and takes no second asking', () => {
    const clip = mount(ChatMargin, {
      props: { citations: [EDITED], focus: null, rechecking: true },
    }).get(hook('chat-clip'))
    expect(clip.get(hook('chat-recheck')).attributes('disabled')).toBeDefined()
  })

  it('says what a re-check found, in the place of the offer', () => {
    const { stale, rechecked } = staleOf('changed')
    const before = mountMargin(stale.citations).get(hook('chat-clip'))
    expect(before.get(hook('chat-anchor')).attributes('data-state')).toBe('edited')
    expect(before.find(hook('chat-recheck')).exists()).toBe(true)

    const after = mountMargin(rechecked.citations).get(hook('chat-clip'))
    const anchor = after.get(hook('chat-anchor'))
    expect(anchor.attributes('data-state')).toBe('edited')
    expect(anchor.attributes('data-status')).toBe('changed')
    expect(after.find(hook('chat-recheck')).exists()).toBe(false)
    // Uncertain, for that reason, and still the sentence its turn read.
    expect(after.attributes('data-certainty')).toBe('uncertain')
    expect(after.findAll(hook('chat-reason')).map((r) => r.attributes('data-reason'))).toEqual([
      'changed_since',
    ])
    expect(after.get(hook('chat-clip-quote')).text()).toBe(
      'Replace the water filter every six months.',
    )

    const moved = mountMargin(staleOf('moved').rechecked.citations).get(hook('chat-clip'))
    expect(moved.get(hook('chat-anchor')).attributes('data-status')).toBe('moved')
    expect(moved.attributes('data-certainty')).toBe('solid')
  })

  it('offers nothing to look for in a document that is gone', () => {
    const clip = mountMargin([GONE]).get(hook('chat-clip'))
    expect(clip.get(hook('chat-anchor')).attributes('data-state')).toBe('gone')
    expect(clip.find(hook('chat-recheck')).exists()).toBe(false)
  })

  it('unfolds its page from anywhere on it, and from the keyboard by its head', async () => {
    const wrapper = mountMargin([SOLID, FIGURES])
    await wrapper.findAll(hook('chat-clip-quote'))[1].trigger('click')
    await wrapper.findAll(hook('chat-clip-open'))[0].trigger('click')
    expect(wrapper.emitted('open')).toEqual([[2], [1]])
    expect(wrapper.get(hook('chat-clip-open')).attributes('aria-label')).toBeTruthy()
  })

  it('is lit when its citation is pointed at, and says when it is itself', async () => {
    const wrapper = mountMargin([SOLID, FIGURES], 2)
    const clips = wrapper.findAll(hook('chat-clip'))
    expect(clips.map((clip) => clip.classes().includes('clip--lit'))).toEqual([false, true])
    await clips[0].trigger('mouseenter')
    await clips[0].trigger('mouseleave')
    await clips[1].trigger('focusin')
    expect(wrapper.emitted('point')).toEqual([[1], [null], [2]])
  })
})

describe('the key of the margin', () => {
  it('has an entry for every reason a clipping shows, and for no other', () => {
    const wrapper = mountMargin([SOLID, FIGURES, GONE])
    const shown = new Set(
      wrapper.findAll(hook('chat-reason')).map((r) => r.attributes('data-reason')),
    )
    const keyed = wrapper.findAll(hook('chat-key-reason')).map((r) => r.attributes('data-reason'))
    expect(shown.size).toBe(4)
    expect(new Set(keyed)).toEqual(shown)
    expect(keyed).toEqual([
      'words_not_in_document',
      'figure_mismatch',
      'fragile_extraction',
      'changed_since',
    ])
    for (const entry of wrapper.findAll(hook('chat-key-reason'))) {
      expect(entry.get('b').text()).not.toBe('')
      expect(entry.text().length).toBeGreaterThan(entry.get('b').text().length + 5)
    }
  })

  it('is absent when nothing is to check, and names the documents by their colour', () => {
    const wrapper = mountMargin([SOLID])
    expect(wrapper.find(hook('chat-margin-key')).exists()).toBe(false)
    expect(wrapper.findAll('.margin-docs li').map((item) => item.text())).toEqual(['D1'])
  })
})
