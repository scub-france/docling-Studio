// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { documentPenStyle } from '../colours'
import { eventsOf, turnOf } from '../fixtures/streams'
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
      'Either party ends the contract with a notice of sixty days. 1 Frost damage is excluded from the cover. 2',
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
    const solid = mountAnswer(turnOf('answer_two_documents'))
    for (const cite of solid.findAll(hook('chat-cite'))) {
      expect(cite.attributes('data-certainty')).toBe('solid')
      expect(cite.classes()).not.toContain('cite--uncertain')
      expect(cite.text()).toMatch(/^\d$/)
    }
    expect(solid.findAll('.span--uncertain')).toHaveLength(0)

    const wrapper = mountAnswer(turnOf('mismatch_and_figures'))
    const cites = wrapper.findAll(hook('chat-cite'))
    expect(cites).toHaveLength(2)
    for (const cite of cites) {
      expect(cite.attributes('data-certainty')).toBe('uncertain')
      expect(cite.classes()).toContain('cite--uncertain')
      // The question mark is drawn; the accessible name says what it means.
      expect(cite.text()).toMatch(/^\d\?$/)
      expect(cite.attributes('aria-label')).toMatch(/à vérifier|to check/)
    }
    const uncertain = wrapper.findAll('.span--uncertain')
    expect(uncertain).toHaveLength(2)
    expect(uncertain[1].text()).toContain('It says so 30 times.')
  })

  it('ties each mark to its sentence while the answer is written, and calls nothing unsourced', () => {
    const events = eventsOf('mismatch_and_figures')
    const proofAt = events.findIndex((record) => record.event?.event === 'proof.updated')
    const before = mountAnswer(turnOf('mismatch_and_figures', proofAt), { live: true })
    // The server has not cut the answer yet: the sentences are guessed.
    expect(before.findAll(hook('chat-cited')).map((sentence) => sentence.text())).toEqual([
      'Replace the water filter every six months. 1?',
      'It says so 30 times. 2?',
    ])
    expect(before.find(hook('chat-unsourced')).exists()).toBe(false)
  })

  it('sets a sentence without a source apart from the cited ones', () => {
    const wrapper = mountAnswer(turnOf('mismatch_and_figures'))
    const unsourced = wrapper.findAll(hook('chat-unsourced'))
    expect(unsourced).toHaveLength(1)
    expect(unsourced[0].text()).toBe('Nothing else is said.')
    expect(unsourced[0].classes()).toContain('span--unsourced')
    expect(unsourced[0].classes()).not.toContain('span--cited')
    expect(unsourced[0].attributes('title')).toBeTruthy()
    for (const cited of wrapper.findAll(hook('chat-cited'))) {
      expect(cited.classes()).not.toContain('span--unsourced')
    }
  })

  it('holds a mark whose citation has not arrived yet, without a colour', () => {
    const events = eventsOf('answer_two_documents')
    const first = events.findIndex((record) => record.event?.event === 'citation.added')
    // The mark is written; the event that says what it cites comes next.
    const wrapper = mountAnswer(turnOf('answer_two_documents', first), { live: true })
    const cite = wrapper.get(hook('chat-cite'))
    expect(cite.attributes('disabled')).toBeDefined()
    expect(cite.classes()).toContain('cite--unknown')
    expect(cite.attributes('data-doc')).toBeUndefined()
    expect(wrapper.find('.span--cited').exists()).toBe(false)
  })

  it('announces the answer once it is written, not word by word', () => {
    const live = mountAnswer(turnOf('answer_two_documents', 12), { live: true })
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
