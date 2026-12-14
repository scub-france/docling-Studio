// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { fetchPerimeters } from '../api'
import { turnOf } from '../fixtures/streams'
import type { ChatTurn, PerimeterChoice } from '../types'
import ChatRail from './ChatRail.vue'

vi.mock('../api', () => ({ fetchPerimeters: vi.fn() }))

const hook = (name: string) => `[data-e2e="${name}"]`
const LIBRARY: PerimeterChoice = { perimeter: { kind: 'library' }, label: '', size: 11 }
const MANUAL: PerimeterChoice = {
  perimeter: { kind: 'document', documentId: 'doc-manual' },
  label: 'manual.pdf',
  size: 1,
}

function mountRail(turn: ChatTurn | null, over: Record<string, unknown> = {}) {
  return mount(ChatRail, {
    props: { perimeter: LIBRARY, turn, locked: false, focus: null, ...over },
  })
}

beforeEach(() => vi.mocked(fetchPerimeters).mockReset())

describe('ChatRail', () => {
  it('says what it will show, before any question', () => {
    const wrapper = mountRail(null)
    expect(wrapper.findAll(hook('chat-staff'))).toHaveLength(0)
    expect(wrapper.get(hook('chat-rail-hint')).text()).not.toBe('')
    expect(wrapper.get(hook('chat-perimeter-echo')).attributes('data-kind')).toBe('library')
  })

  it('shows one staff per document kept, in rank order, each under its label and colour', () => {
    const wrapper = mountRail(turnOf('find_library'))
    const staffs = wrapper.findAll(hook('chat-staff'))
    expect(staffs.map((staff) => staff.attributes('data-label'))).toEqual(['D1', 'D2', 'D3'])
    expect(staffs.every((staff) => staff.attributes('data-kept') === 'true')).toBe(true)
    expect(staffs.every((staff) => staff.attributes('data-reason') === 'ranked')).toBe(true)
    expect(staffs.map((staff) => staff.get('.doc-mark').text())).toEqual(['D1', 'D2', 'D3'])
    const pens = staffs.map((staff) => /--pen: (#\w+)/.exec(staff.attributes('style') ?? '')?.[1])
    expect(new Set(pens).size).toBe(3)
  })

  it('lights the bars of the sections read, and marks those the ranking offered', () => {
    const wrapper = mountRail(turnOf('one_document'), { perimeter: MANUAL })
    const bars = wrapper.findAll(hook('chat-bar'))
    expect(
      bars.map((bar) => [bar.attributes('data-position'), bar.attributes('data-read')]),
    ).toEqual([
      ['0', 'true'],
      ['1', 'false'],
      ['2', 'true'],
      ['3', 'false'],
      ['4', 'true'],
    ])
    expect(bars[1].classes()).toContain('bar--offered')
    expect(wrapper.findAll(hook('chat-read')).map((row) => row.text())).toEqual([
      expect.stringContaining('2 Maintenance'),
      expect.stringContaining('Heat pump manual'),
      expect.stringContaining('4 Safety'),
    ])
  })

  it('lights the bars as the events of a running turn arrive', async () => {
    const wrapper = mountRail(turnOf('one_document', 3), { perimeter: MANUAL })
    const read = () => wrapper.findAll(`${hook('chat-bar')}[data-read="true"]`).length
    expect(read()).toBe(0)
    await wrapper.setProps({ turn: turnOf('one_document', 4) })
    expect(read()).toBe(1)
    await wrapper.setProps({ turn: turnOf('one_document', 6) })
    expect(read()).toBe(3)
  })

  it('says how many documents the ranking set aside, and how many more are not shown', async () => {
    const wrapper = mountRail(turnOf('find_library'))
    const notShown = wrapper.get(hook('chat-not-shown'))
    expect(notShown.attributes('data-count')).toBe('3')
    expect(notShown.text()).toContain('3')
    const aside = wrapper.get(hook('chat-set-aside'))
    expect(aside.attributes('data-count')).toBe('5')
    expect(aside.attributes('aria-expanded')).toBe('false')
    expect(wrapper.findAll(hook('chat-staff'))).toHaveLength(3)

    // The whole row unfolds the documents set aside, as staffs that were not kept.
    await aside.trigger('click')
    expect(aside.attributes('aria-expanded')).toBe('true')
    const all = wrapper.findAll(hook('chat-staff'))
    expect(all).toHaveLength(8)
    expect(all.slice(3).every((staff) => staff.attributes('data-kept') === 'false')).toBe(true)
    // A document set aside has no reason to be read: its staff says none.
    expect(all.slice(3).every((staff) => staff.attributes('data-reason') === undefined)).toBe(true)
  })

  it('shows neither line when every document of the perimeter is on a staff', () => {
    const wrapper = mountRail(turnOf('one_document'), { perimeter: MANUAL })
    expect(wrapper.find(hook('chat-not-shown')).exists()).toBe(false)
    expect(wrapper.find(hook('chat-set-aside')).exists()).toBe(false)
  })

  it('puts each citation on its staff: a number when solid, a hollow one with a question mark to check', () => {
    const solid = mountRail(turnOf('answer_two_documents'))
    const sure = solid.findAll(hook('chat-staff-cite'))
    expect(
      sure.map((cite) => [cite.attributes('data-n'), cite.attributes('data-certainty')]),
    ).toEqual([
      ['1', 'solid'],
      ['2', 'solid'],
    ])
    expect(sure.map((cite) => cite.text())).toEqual(['1', '2'])
    expect(sure[0].classes()).not.toContain('cite--uncertain')

    const wrapper = mountRail(turnOf('mismatch_and_figures'), { perimeter: MANUAL })
    const cites = wrapper.findAll(hook('chat-staff-cite'))
    expect(
      cites.map((cite) => [cite.attributes('data-n'), cite.attributes('data-certainty')]),
    ).toEqual([
      ['1', 'uncertain'],
      ['2', 'uncertain'],
    ])
    expect(cites.map((cite) => cite.text())).toEqual(['1?', '2?'])
    expect(cites[1].classes()).toContain('cite--uncertain')
    expect(cites[1].attributes('aria-label')).toMatch(/à vérifier|to check/)
  })

  it('reports the citation clicked, and the first citation of a section read', async () => {
    const wrapper = mountRail(turnOf('mismatch_and_figures'), { perimeter: MANUAL, focus: 2 })
    expect(wrapper.findAll(hook('chat-staff-cite'))[1].attributes('aria-pressed')).toBe('true')
    await wrapper.findAll(hook('chat-staff-cite'))[1].trigger('click')
    await wrapper.findAll(hook('chat-read'))[0].trigger('click')
    expect(wrapper.emitted('cite')).toEqual([[2], [1]])
  })

  it('unfolds what the ranking saw of a section the answer does not cite', async () => {
    const wrapper = mountRail(turnOf('one_document'), { perimeter: MANUAL })
    const row = wrapper.findAll(hook('chat-read'))[0]
    expect(row.attributes('aria-expanded')).toBe('false')
    await row.trigger('click')
    expect(row.attributes('aria-expanded')).toBe('true')
    expect(wrapper.get('.read-note').text()).toContain('Replace the water filter every six months')
  })

  it('names the documents that could not be read', () => {
    const wrapper = mountRail(turnOf('find_nothing_readable'), { perimeter: MANUAL })
    const skipped = wrapper.get(hook('chat-skipped'))
    expect(skipped.attributes('data-reason')).toBe('unreadable')
    expect(skipped.text()).toContain('scan.pdf')
  })

  it('says when the turn shown searched another perimeter than the next question will', () => {
    const same = mountRail(turnOf('find_library'))
    const other = mountRail(turnOf('find_library'), { perimeter: MANUAL })
    expect(other.get(hook('chat-rail-hint')).text()).not.toBe(
      same.get(hook('chat-rail-hint')).text(),
    )
    expect(other.get(hook('chat-rail-hint')).text()).toMatch(/Toute la bibliothèque|Whole library/)
  })

  it('names every colour and shape it uses', () => {
    const key = mountRail(turnOf('mismatch_and_figures')).get(hook('chat-rail-key'))
    expect(key.findAll('li')).toHaveLength(6)
    expect(key.find('.key-cite--uncertain').text()).toBe('2?')
  })

  it('locks the perimeter while a turn runs', () => {
    const wrapper = mountRail(turnOf('one_document', 3), { locked: true })
    expect(wrapper.get(hook('chat-perimeter-echo')).attributes('disabled')).toBeDefined()
  })
})
