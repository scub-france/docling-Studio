// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import type { ChatCitation } from '../citationTypes'
import { turnOf } from '../fixtures/streams'
import { CLIP_DPI } from '../pageBinding'
import ChatMargin from './ChatMargin.vue'

const hook = (name: string) => `[data-e2e="${name}"]`
const [SOLID, FIGURES, WORDS] = turnOf('mismatch_and_figures').citations
const GONE: ChatCitation = {
  ...WORDS,
  anchorState: { state: 'gone', recheck: null },
  certainty: { level: 'uncertain', reasons: ['words_not_in_document', 'changed_since'] },
}
const EDITED: ChatCitation = { ...SOLID, anchorState: { state: 'edited', recheck: null } }

const mountMargin = (citations: ChatCitation[], focus: number | null = null) =>
  mount(ChatMargin, { props: { citations, focus } })

describe('a clipping', () => {
  it('shows the piece of page, the sentence of the document, and where it comes from', () => {
    const clip = mountMargin([SOLID]).get(hook('chat-clip'))
    expect(clip.attributes('data-n')).toBe('1')
    expect(clip.attributes('data-certainty')).toBe('solid')
    const image = clip.get(`${hook('chat-clip-image')} img`)
    expect(image.attributes('src')).toBe(
      `/api/documents/doc-manual/preview?page=1&dpi=${CLIP_DPI}&format=webp`,
    )
    // The words pointed at are passed over on the page itself.
    expect(clip.findAll('.clip-stroke')).toHaveLength(SOLID.marks.length)
    expect(clip.get(hook('chat-clip-quote')).text()).toBe(
      'Replace the water filter every six months.',
    )
    expect(clip.get(hook('chat-clip-where')).text()).toBe('D1 · 2 Maintenance · p. 1')
  })

  it('says one line per link of the proof, each with its status', () => {
    const clips = mountMargin([SOLID, FIGURES, WORDS]).findAll(hook('chat-clip'))
    const statuses = clips.map((clip) =>
      ['passage', 'relation', 'extraction'].map((link) =>
        clip.get(hook(`chat-proof-${link}`)).attributes('data-status'),
      ),
    )
    expect(statuses).toEqual([
      ['exact', 'unmeasured', 'sound'],
      ['selected', 'figure_mismatch', 'sound'],
      ['mismatch', 'unmeasured', 'sound'],
    ])
    for (const clip of clips) {
      for (const link of ['passage', 'relation', 'extraction']) {
        const line = clip.get(hook(`chat-proof-${link}`))
        expect(line.get('dt').text()).not.toBe('')
        expect(line.get('dd').text()).not.toBe('')
      }
    }
    expect(clips[1].get(hook('chat-proof-relation')).text()).toContain('15')
  })

  it('tells a citation to check by its shape and its words, and says why', () => {
    const clips = mountMargin([SOLID, FIGURES]).findAll(hook('chat-clip'))
    expect(clips[0].classes()).not.toContain('clip--uncertain')
    expect(clips[0].findAll(hook('chat-reason'))).toHaveLength(0)
    expect(clips[1].classes()).toContain('clip--uncertain')
    expect(clips[1].get('.clip-n').text()).toBe('2?')
    expect(clips[1].findAll(hook('chat-reason')).map((r) => r.attributes('data-reason'))).toEqual([
      'figure_mismatch',
    ])
  })

  it('keeps the sentence and the title of a deleted document, without an image', () => {
    const clip = mountMargin([GONE]).get(hook('chat-clip'))
    expect(clip.find('img').exists()).toBe(false)
    expect(clip.find(hook('chat-clip-image')).exists()).toBe(false)
    expect(clip.get(hook('chat-clip-no-image')).text()).not.toBe('')
    expect(clip.get(hook('chat-clip-quote')).text()).toBe(GONE.quote)
    expect(clip.get(hook('chat-clip-where')).text()).toContain('4 Safety')
    expect(clip.get(hook('chat-anchor')).attributes('data-state')).toBe('gone')
  })

  it('falls back to the text when the image cannot be loaded', async () => {
    const clip = mountMargin([SOLID]).get(hook('chat-clip'))
    await clip.get('img').trigger('error')
    expect(clip.find('img').exists()).toBe(false)
    expect(clip.get(hook('chat-clip-quote')).text()).toBe(SOLID.quote)
  })

  it('says what became of the document since, and offers nothing to do about it', () => {
    const clip = mountMargin([EDITED]).get(hook('chat-clip'))
    expect(clip.get(hook('chat-anchor')).attributes('data-state')).toBe('edited')
    expect(clip.find(hook('chat-recheck')).exists()).toBe(false)
    expect(clip.findAll('button')).toHaveLength(1)
    expect(mountMargin([SOLID]).find(hook('chat-anchor')).exists()).toBe(false)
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
    expect(shown.size).toBe(3)
    expect(new Set(keyed)).toEqual(shown)
    expect(keyed).toEqual(['words_not_in_document', 'figure_mismatch', 'changed_since'])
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
