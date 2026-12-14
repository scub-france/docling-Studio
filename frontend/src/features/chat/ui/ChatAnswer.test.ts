// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { documentPenStyle } from '../colours'
import { turnOf } from '../fixtures/streams'
import type { ChatTurn } from '../types'
import ChatAnswer from './ChatAnswer.vue'

const hook = (name: string) => `[data-e2e="${name}"]`

function mountAnswer(turn: ChatTurn, over: { live?: boolean; focus?: number | null } = {}) {
  return mount(ChatAnswer, {
    props: {
      answer: turn.answer,
      citations: turn.citations,
      claims: turn.claims,
      live: over.live ?? false,
      focus: over.focus ?? null,
    },
  })
}

describe('ChatAnswer', () => {
  it('writes the answer as text, with a numbered mark per citation', () => {
    const wrapper = mountAnswer(turnOf('answer_two_documents'))
    expect(wrapper.text().replace(/\s+/g, ' ')).toBe(
      'The compressor is covered for five years 1. The warranty is void when the casing is opened by a technician the maker has not approved 2.',
    )
    expect(wrapper.findAll(hook('chat-cite')).map((cite) => cite.attributes('data-n'))).toEqual([
      '1',
      '2',
    ])
  })

  it('draws each cited sentence and its mark with the pen of the document it cites', () => {
    const wrapper = mountAnswer(turnOf('answer_two_documents'))
    const cites = wrapper.findAll(hook('chat-cite'))
    expect(cites.map((cite) => cite.attributes('data-doc'))).toEqual(['D1', 'D2'])
    const sentences = wrapper.findAll(hook('chat-cited'))
    expect(sentences).toHaveLength(2)
    for (const [index, label] of ['D1', 'D2'].entries()) {
      const pen = documentPenStyle(label)['--pen']
      expect(sentences[index].attributes('style')).toContain(`--pen: ${pen}`)
      expect(cites[index].attributes('style')).toContain(`--pen: ${pen}`)
    }
  })

  it('tells a citation to check by its shape and its name, not by colour alone', () => {
    const wrapper = mountAnswer(turnOf('mismatch_and_figures'))
    const [solid, figures, words] = wrapper.findAll(hook('chat-cite'))
    expect(solid.attributes('data-certainty')).toBe('solid')
    expect(solid.classes()).not.toContain('cite--uncertain')
    expect(solid.text()).toBe('1')
    for (const cite of [figures, words]) {
      expect(cite.attributes('data-certainty')).toBe('uncertain')
      expect(cite.classes()).toContain('cite--uncertain')
      // The question mark is drawn; the accessible name says what it means.
      expect(cite.text()).toMatch(/^\d\?$/)
      expect(cite.attributes('aria-label')).toMatch(/à vérifier|to check/)
    }
    const uncertain = wrapper.findAll('.span--uncertain')
    expect(uncertain).toHaveLength(2)
    expect(uncertain[0].text()).toContain('15 newton metres')
  })

  it('shows a citation solid until the proof says otherwise', () => {
    const proofAt = 14
    const before = mountAnswer(turnOf('mismatch_and_figures', proofAt), { live: true })
    expect(
      before.findAll(hook('chat-cite')).map((cite) => cite.attributes('data-certainty')),
    ).toEqual(['solid', 'solid', 'uncertain'])
    expect(before.find(hook('chat-unsourced')).exists()).toBe(false)
  })

  it('sets a sentence without a source apart from the cited ones', () => {
    const wrapper = mountAnswer(turnOf('mismatch_and_figures'))
    const unsourced = wrapper.findAll(hook('chat-unsourced'))
    expect(unsourced).toHaveLength(1)
    expect(unsourced[0].text()).toBe('Regular upkeep keeps the unit efficient.')
    expect(unsourced[0].classes()).toContain('span--unsourced')
    expect(unsourced[0].classes()).not.toContain('span--cited')
    expect(unsourced[0].attributes('title')).toBeTruthy()
    for (const cited of wrapper.findAll(hook('chat-cited'))) {
      expect(cited.classes()).not.toContain('span--unsourced')
    }
  })

  it('holds a mark whose citation has not arrived yet, without a colour', () => {
    const wrapper = mountAnswer(turnOf('answer_two_documents', 8), { live: true })
    const cite = wrapper.get(hook('chat-cite'))
    expect(cite.attributes('disabled')).toBeDefined()
    expect(cite.classes()).toContain('cite--unknown')
    expect(cite.attributes('data-doc')).toBeUndefined()
    expect(wrapper.find('.span--cited').exists()).toBe(false)
  })

  it('announces the answer once it is written, not word by word', () => {
    const live = mountAnswer(turnOf('answer_two_documents', 8), { live: true })
    expect(live.attributes('aria-live')).toBe('polite')
    expect(live.attributes('aria-busy')).toBe('true')
    expect(live.find('.caret').exists()).toBe(true)
    const done = mountAnswer(turnOf('answer_two_documents'))
    expect(done.attributes('aria-busy')).toBe('false')
    expect(done.find('.caret').exists()).toBe(false)
  })

  it('says which citation is pointed at, and reports a click on a mark', async () => {
    const wrapper = mountAnswer(turnOf('answer_two_documents'), { focus: 2 })
    const [first, second] = wrapper.findAll(hook('chat-cite'))
    expect(first.attributes('aria-pressed')).toBe('false')
    expect(second.attributes('aria-pressed')).toBe('true')
    expect(second.attributes('title')).toBe('D2 · Exclusions · p. 1')
    await first.trigger('click')
    expect(wrapper.emitted('cite')).toEqual([[1]])
  })

  it('renders markup in an answer as the characters it is', () => {
    const turn = turnOf('answer_two_documents')
    const wrapper = mountAnswer({
      ...turn,
      answer: '<img src=x onerror=alert(1)> <b>bold</b> ⟦1⟧.',
      claims: [],
    })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('b').exists()).toBe(false)
    expect(wrapper.text()).toContain('<img src=x onerror=alert(1)>')
  })
})
