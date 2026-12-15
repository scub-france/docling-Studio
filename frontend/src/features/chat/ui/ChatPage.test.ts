// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { useFeatureFlagStore } from '@/features/feature-flags'
import { ROUTES } from '@/shared/routing/names'
import {
  cancelTurn,
  createConversation,
  fetchPerimeters,
  listConversations,
  openTurnEvents,
  readConversation,
  recheckTurn,
  startTurn,
  updateConversation,
} from '../api'
import { staleOf } from '../fixtures/stale'
import { STORED_TURNS, turnOf } from '../fixtures/streams'
import { mixedTurn } from '../fixtures/variants'
import { asWire, closedStream, conversationOf, framesOf, openStream } from '../fixtures/wire'
import type { ChatTurn, ConversationDetail } from '../types'
import ChatPage from './ChatPage.vue'

vi.mock('../api', async (original) => ({
  ...(await original<typeof import('../api')>()),
  listConversations: vi.fn(),
  createConversation: vi.fn(),
  readConversation: vi.fn(),
  updateConversation: vi.fn(),
  deleteConversation: vi.fn(),
  fetchPerimeters: vi.fn(),
  startTurn: vi.fn(),
  cancelTurn: vi.fn(),
  recheckTurn: vi.fn(),
  openTurnEvents: vi.fn(),
}))

// The scene and the analysis it draws are the editor's: here, only that the page gets them.
vi.mock('@/features/analysis-editor', async () => {
  const { defineComponent, h } = await import('vue')
  const { buildReadElements } = await import('@/features/analysis-editor/readElements')
  const { ZOOM_LEVELS, computePageBox } = await import('@/features/analysis-editor/editorView')
  const AnalysisScene = defineComponent({
    name: 'AnalysisScene',
    inheritAttrs: false,
    setup(_, { expose }) {
      expose({ reveal: async () => {} })
      return () => h('div', { 'data-e2e': 'scene-stub' })
    },
  })
  return { AnalysisScene, buildReadElements, ZOOM_LEVELS, computePageBox }
})
vi.mock('@/features/analysis', () => ({
  fetchAnalysis: vi.fn(async (id: string) => ({ id, documentId: 'doc-manual', pagesJson: '[]' })),
}))
vi.mock('@/features/page-review/api', () => ({
  fetchPageReviews: vi.fn(async (analysisId: string) => ({
    analysisId,
    pageCount: 0,
    verifiedCount: 0,
    pages: [],
  })),
}))

const hook = (name: string) => `[data-e2e="${name}"]`
const TURN = '00000000-0000-4000-8000-000000000001'
const CONV = '00000000-0000-0000-0000-000000000001'
const Stub = { template: '<div />' }

let wrapper: VueWrapper
let router: Router

/** The page at an address, as a reload of that address gives it. */
async function load(path: string, options: { keepPinia?: boolean } = {}): Promise<VueWrapper> {
  if (!options.keepPinia) setActivePinia(createPinia())
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/chat/:conversationId?',
        name: ROUTES.CHAT,
        component: ChatPage,
        props: (route) => ({
          conversationId: route.params.conversationId
            ? String(route.params.conversationId)
            : undefined,
        }),
      },
      { path: '/settings', name: ROUTES.SETTINGS, component: Stub },
      { path: '/analyses/:id', name: ROUTES.ANALYSIS_DETAIL, component: Stub },
    ],
  })
  await router.push(path)
  await router.isReady()
  wrapper = mount(
    { template: '<RouterView />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
  return wrapper
}

const serve = (detail: ConversationDetail) => vi.mocked(readConversation).mockResolvedValue(detail)
const settle = async (): Promise<void> => {
  for (let i = 0; i < 20; i += 1) await new Promise((resolve) => setTimeout(resolve, 0))
  await flushPromises()
}
const turnStatus = () =>
  wrapper.findAll(hook('chat-turn')).map((turn) => turn.attributes('data-status'))
const barsRead = () => wrapper.findAll(`${hook('chat-bar')}[data-read="true"]`).length
const second = (turn: ChatTurn): ChatTurn => ({ ...turn, id: 'turn-2', position: 2 })

async function ask(question: string): Promise<void> {
  await wrapper.get(hook('chat-composer-input')).setValue(question)
  await wrapper.get(hook('chat-run')).trigger('click')
  await wrapper.get('form').trigger('submit')
  await settle()
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(listConversations).mockResolvedValue({ items: [], nextBefore: null })
  vi.mocked(fetchPerimeters).mockResolvedValue({
    library: { size: 11, preparing: 0 },
    tags: [{ key: 'heat-pump', label: 'heat-pump', size: 2 }],
    documents: [],
  })
  vi.stubGlobal('crypto', { randomUUID: () => TURN })
})
afterEach(() => wrapper?.unmount())

describe('ChatPage, with a model outside this machine', () => {
  it('says before the first question that what is read is sent to it, and only then', async () => {
    await load('/chat')
    expect(wrapper.find(hook('chat-hosted-notice')).exists()).toBe(false)
    wrapper.unmount()

    setActivePinia(createPinia())
    const flags = useFeatureFlagStore()
    flags.chatLevel = 'answer'
    flags.askRemote = 'Anthropic'
    await load('/chat', { keepPinia: true })
    const notice = wrapper.get(hook('chat-hosted-notice'))
    expect(notice.text()).toContain('Anthropic')
    expect(wrapper.findAll(hook('chat-turn'))).toHaveLength(0)

    // At level "find" no model writes: nothing leaves.
    flags.chatLevel = 'find'
    await flushPromises()
    expect(wrapper.find(hook('chat-hosted-notice')).exists()).toBe(false)
  })
})

describe('ChatPage, while the documents of the library are being prepared', () => {
  it('says how many are being prepared rather than an empty library', async () => {
    vi.mocked(fetchPerimeters).mockResolvedValue({
      library: { size: 0, preparing: 6 },
      tags: [],
      documents: [],
    })
    await load('/chat')
    expect(wrapper.get(hook('chat-preparing')).text()).toMatch(/6 documents/)
    wrapper.unmount()

    vi.mocked(fetchPerimeters).mockResolvedValue({
      library: { size: 6, preparing: 0 },
      tags: [],
      documents: [],
    })
    await load('/chat')
    expect(wrapper.find(hook('chat-preparing')).exists()).toBe(false)
  })
})

describe('ChatPage, before any question', () => {
  it('invites to ask over the whole library, and opens no conversation yet', async () => {
    await load('/chat')
    expect(wrapper.find(hook('chat-page')).exists()).toBe(true)
    expect(wrapper.find(hook('chat-invitation')).exists()).toBe(true)
    const menu = wrapper.get(hook('chat-perimeter-menu'))
    expect(menu.attributes('data-kind')).toBe('library')
    expect(menu.attributes('data-size')).toBe('11')
    expect(wrapper.findAll(hook('chat-staff'))).toHaveLength(0)
    expect(createConversation).not.toHaveBeenCalled()
    expect(readConversation).not.toHaveBeenCalled()
  })

  it('opens the conversation with the first question, gives it its address, and draws the turn as its events come', async () => {
    await load('/chat')
    vi.mocked(createConversation).mockResolvedValue({
      id: CONV,
      title: '',
      perimeter: { kind: 'library' },
      perimeterLabel: '',
      createdAt: '2026-12-14T09:00:00Z',
      updatedAt: '2026-12-14T09:00:00Z',
    })
    vi.mocked(startTurn).mockResolvedValue(asWire(turnOf('find_library', 1)))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    const frames = framesOf('find_library')

    await ask('How long is the compressor covered, and which notice ends the contract?')
    expect(createConversation).toHaveBeenCalledWith({ kind: 'library' })
    expect(router.currentRoute.value.params.conversationId).toBe(CONV)
    expect(readConversation).not.toHaveBeenCalled()
    expect(turnStatus()).toEqual(['running'])
    expect(wrapper.find(hook('chat-invitation')).exists()).toBe(false)
    expect(wrapper.find(hook('chat-stop')).exists()).toBe(true)

    // The documents, the ranking, then the first two sections read.
    stream.send(...frames.slice(1, 5))
    await settle()
    expect(wrapper.findAll(hook('chat-staff')).map((s) => s.attributes('data-label'))).toEqual([
      'D1',
      'D2',
      'D3',
    ])
    expect(barsRead()).toBe(2)

    stream.send(...frames.slice(5))
    stream.end()
    await settle()
    expect(turnStatus()).toEqual(['completed'])
    expect(barsRead()).toBe(3)
    expect(wrapper.get(hook('chat-not-shown')).attributes('data-count')).toBe('3')
    expect(wrapper.find(hook('chat-run')).exists()).toBe(true)
    // Without a model, the sections read are the result, each a way into its analysis.
    expect(wrapper.findAll(hook('chat-found-section'))).toHaveLength(3)
    expect(wrapper.find(hook('chat-find-note')).exists()).toBe(true)
  })
})

describe('ChatPage, reloaded during a turn', () => {
  it('shows the turn still running, then finished', async () => {
    serve(conversationOf([turnOf('one_document', 3)]))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    await load(`/chat/${CONV}`)

    expect(turnStatus()).toEqual(['running'])
    expect(wrapper.get(hook('chat-question')).text()).toContain('water filter')
    expect(wrapper.find(hook('chat-status')).exists()).toBe(true)
    expect(wrapper.find(hook('chat-stop')).exists()).toBe(true)
    expect(wrapper.findAll(hook('chat-staff'))).toHaveLength(1)
    expect(barsRead()).toBe(0)
    expect(vi.mocked(openTurnEvents).mock.calls[0].slice(0, 2)).toEqual([TURN, 3])
    // The perimeter cannot change under a turn that runs.
    expect(wrapper.get(hook('chat-perimeter-menu')).attributes('disabled')).toBeDefined()
    expect(wrapper.get(hook('chat-perimeter-echo')).attributes('disabled')).toBeDefined()

    stream.send(...framesOf('one_document').slice(3))
    stream.end()
    await settle()
    expect(turnStatus()).toEqual(['completed'])
    expect(barsRead()).toBe(3)
    expect(wrapper.find(hook('chat-status')).exists()).toBe(false)
    expect(wrapper.find(hook('chat-stop')).exists()).toBe(false)
    expect(wrapper.get(hook('chat-perimeter-menu')).attributes('disabled')).toBeUndefined()
    expect(wrapper.get(hook('chat-summary')).text()).toContain('3')
  })

  it('follows the turn as it grows only while the reader is at the bottom of the thread', async () => {
    const frames = framesOf('one_document')
    serve(conversationOf([turnOf('one_document', 3)]))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    await load(`/chat/${CONV}`)
    const thread = wrapper.get('.note-scroll').element as HTMLElement
    const scrollTo = vi.fn()
    Object.assign(thread, { scrollTo })
    Object.defineProperties(thread, {
      scrollHeight: { configurable: true, value: 2000 },
      clientHeight: { configurable: true, value: 400 },
    })
    const scrollAt = async (top: number) => {
      thread.scrollTop = top
      await wrapper.get('.note-scroll').trigger('scroll')
    }

    // Scrolled up to read: the turn grows below, the thread stays where it is.
    await scrollAt(300)
    stream.send(frames[3])
    await settle()
    expect(scrollTo).not.toHaveBeenCalled()

    // Back at the bottom: it is followed again.
    await scrollAt(1600)
    stream.send(frames[4])
    await settle()
    expect(scrollTo).toHaveBeenCalled()
    stream.end()
    await settle()
  })

  it('leaving the page stops listening, and never stops the turn', async () => {
    serve(conversationOf([turnOf('one_document', 3)]))
    vi.mocked(openTurnEvents).mockResolvedValue(openStream().response)
    await load(`/chat/${CONV}`)
    const signal = vi.mocked(openTurnEvents).mock.calls[0][2]!
    wrapper.unmount()
    expect(signal.aborted).toBe(true)
    expect(cancelTurn).not.toHaveBeenCalled()
  })
})

describe('ChatPage, stopping a turn', () => {
  it('leaves the partial answer on screen, marked stopped, after a reload too', async () => {
    const frames = framesOf('cancelled_answer')
    // The reader stops while the second sentence is being written.
    const at = frames.length - 3
    serve(conversationOf([turnOf('cancelled_answer', at)]))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    vi.mocked(cancelTurn).mockResolvedValue('running')
    await load(`/chat/${CONV}`)
    expect(wrapper.get(hook('chat-answer')).text()).toContain('a notice of sixty days')

    await wrapper.get(hook('chat-stop')).trigger('click')
    expect(cancelTurn).toHaveBeenCalledWith(TURN)
    stream.send(...frames.slice(at))
    stream.end()
    await settle()
    expect(turnStatus()).toEqual(['cancelled'])
    expect(wrapper.find(hook('chat-stopped')).exists()).toBe(true)
    expect(wrapper.get(hook('chat-answer')).text()).toContain('Frost damage')
    expect(wrapper.findAll(hook('chat-cite'))).toHaveLength(1)
    expect(wrapper.get(hook('chat-answer')).attributes('aria-busy')).toBe('false')

    // The reload: the server returns the turn it stored when it was stopped.
    wrapper.unmount()
    serve(conversationOf([STORED_TURNS.cancelled_answer]))
    await load(`/chat/${CONV}`)
    expect(turnStatus()).toEqual(['cancelled'])
    expect(wrapper.find(hook('chat-stopped')).exists()).toBe(true)
    expect(wrapper.get(hook('chat-answer')).text()).toContain('Frost damage')
    expect(wrapper.findAll(hook('chat-cite'))).toHaveLength(1)
    expect(wrapper.find(hook('chat-stop')).exists()).toBe(false)
  })
})

describe('ChatPage, a finished answer', () => {
  it('makes an uncertain citation recognisable with no margin: hollow in the answer and on its staff, counted in the summary', async () => {
    serve(conversationOf([turnOf('mismatch_and_figures')]))
    await load(`/chat/${CONV}`)
    const certainty = (name: string) =>
      wrapper.findAll(hook(name)).map((cite) => cite.attributes('data-certainty'))
    expect(certainty('chat-cite')).toEqual(['uncertain', 'uncertain'])
    expect(certainty('chat-staff-cite')).toEqual(['uncertain', 'uncertain'])
    for (const name of ['chat-cite', 'chat-staff-cite']) {
      const hollow = wrapper.findAll(`${hook(name)}[data-certainty="uncertain"]`)
      expect(hollow.every((cite) => cite.classes().includes('cite--uncertain'))).toBe(true)
      expect(hollow.map((cite) => cite.text())).toEqual(['1?', '2?'])
    }
    const summary = wrapper.get(hook('chat-summary'))
    expect(summary.attributes('data-solid')).toBe('0')
    expect(summary.attributes('data-uncertain')).toBe('2')
    expect(summary.attributes('data-unsourced')).toBe('1')
    expect(wrapper.get(hook('chat-summary-check')).text()).toContain('2')
    expect(wrapper.findAll(hook('chat-unsourced'))).toHaveLength(1)
    // Written on this machine: nothing says the excerpts left it.
    expect(wrapper.find(hook('chat-sent')).exists()).toBe(false)
    // All of it with the margin closed, as it is when a conversation opens.
    expect(wrapper.get(hook('chat-margin-toggle')).attributes('data-mode')).toBe('none')
    expect(wrapper.findAll(hook('chat-clip'))).toHaveLength(0)
  })

  it('tells a solid citation from one to check in the same answer, and counts each', async () => {
    serve(conversationOf([mixedTurn()]))
    await load(`/chat/${CONV}`)
    expect(wrapper.findAll(hook('chat-cite')).map((cite) => cite.text())).toEqual(['1', '2?'])
    expect(wrapper.findAll(hook('chat-staff-cite')).map((cite) => cite.text())).toEqual(['1', '2?'])
    const summary = wrapper.get(hook('chat-summary'))
    expect(summary.attributes('data-solid')).toBe('1')
    expect(summary.attributes('data-uncertain')).toBe('1')
    expect(summary.attributes('data-unsourced')).toBe('0')
  })

  it('says who the excerpts were sent to when the answer was written outside this machine', async () => {
    const turn = turnOf('answer_two_documents')
    serve(conversationOf([{ ...turn, sent: { provider: 'Anthropic', sections: 3, documents: 2 } }]))
    await load(`/chat/${CONV}`)
    const sent = wrapper.get(hook('chat-sent')).text()
    expect(sent).toContain('Anthropic')
    expect(sent).toMatch(/3 sections/)
    expect(sent).toMatch(/2 documents/)
  })

  it('says what a stopped or failed turn had sent outside this machine, as an answer does', async () => {
    for (const name of ['cancelled_answer', 'failed_model'] as const) {
      const turn = turnOf(name)
      const sent = { provider: 'Anthropic', sections: turn.reads.length, documents: 1 }
      serve(conversationOf([{ ...turn, sent }]))
      await load(`/chat/${CONV}`)
      expect(wrapper.get(hook('chat-sent')).text()).toContain('Anthropic')
      wrapper.unmount()
    }
  })

  it('points at a citation from either side: its mark in the answer, its number on the staff', async () => {
    serve(conversationOf([turnOf('mismatch_and_figures')]))
    await load(`/chat/${CONV}`)
    const pressed = (name: string) =>
      wrapper.findAll(hook(name)).map((cite) => cite.attributes('aria-pressed'))
    await wrapper.findAll(hook('chat-staff-cite'))[1].trigger('click')
    expect(pressed('chat-cite')).toEqual(['false', 'true'])
    expect(pressed('chat-staff-cite')).toEqual(['false', 'true'])
    await wrapper.findAll(hook('chat-cite'))[1].trigger('click')
    expect(pressed('chat-cite')).toEqual(['false', 'false'])
    // The count of citations to check leads to the first of them.
    await wrapper.get(hook('chat-summary-check')).trigger('click')
    expect(pressed('chat-staff-cite')).toEqual(['true', 'false'])
  })

  it('says how the question was understood, who wrote, and why each document is read', async () => {
    // A follow-up: the question was rewritten to stand alone, and the
    // document the turn before cited is read again.
    const turn = turnOf('answer_two_documents')
    const [first, cited] = turn.documents
    serve(
      conversationOf([
        {
          ...turn,
          standalone: 'Is frost damage excluded from the warranty?',
          documents: [first, { ...cited, reason: 'previous' }],
        },
      ]),
    )
    await load(`/chat/${CONV}`)
    expect(wrapper.get(hook('chat-understood-as')).text()).toContain(
      'Is frost damage excluded from the warranty?',
    )
    expect(wrapper.get('.chat-model').text()).toBe('stub')
    expect(wrapper.findAll(hook('chat-staff')).map((s) => s.attributes('data-reason'))).toEqual([
      'ranked',
      'previous',
    ])
  })

  it('says nothing of how a question was understood when it was asked as it stands', async () => {
    serve(conversationOf([turnOf('answer_two_documents')]))
    await load(`/chat/${CONV}`)
    expect(wrapper.find(hook('chat-understood-as')).exists()).toBe(false)
  })

  it('says "not found" as an outcome, with what was read of each document', async () => {
    const turn = turnOf('not_found_two_rounds')
    const skipped = [{ documentId: 'doc-blank', title: 'scan.pdf', reason: 'unreadable' as const }]
    serve(conversationOf([{ ...turn, skipped }]))
    await load(`/chat/${CONV}`)
    const miss = wrapper.get(hook('chat-not-found'))
    const rows = miss.findAll(hook('chat-not-found-document'))
    expect(rows.map((row) => row.attributes('data-label'))).toEqual(['D1'])
    expect(rows[0].text()).toMatch(/5\D+5\D+100/)
    expect(miss.text()).toContain('scan.pdf')
    // The outcome says it: no sentence of the model came before it.
    expect(turn.answer).toBe('')
    expect(wrapper.find(hook('chat-answer')).exists()).toBe(false)
    expect(wrapper.get(hook('chat-turn')).attributes('data-found')).toBe('false')
  })

  it('keeps what a failed turn wrote, says why it failed, and asks again on demand', async () => {
    serve(conversationOf([turnOf('failed_model')]))
    await load(`/chat/${CONV}`)
    expect(turnStatus()).toEqual(['failed'])
    expect(wrapper.get(hook('chat-answer')).text()).toContain('every six months')
    expect(wrapper.findAll(hook('chat-cite'))).toHaveLength(1)
    expect(wrapper.get(hook('chat-failure')).attributes('data-code')).toBe('model_unavailable')
    vi.mocked(startTurn).mockResolvedValue(asWire(second(turnOf('one_document', 1))))
    vi.mocked(openTurnEvents).mockResolvedValue(closedStream())
    await wrapper.get(hook('chat-retry')).trigger('click')
    await flushPromises()
    expect(vi.mocked(startTurn).mock.calls[0][2]).toBe(
      'How often should the water filter be replaced, unplugged?',
    )
  })

  it('reads a failure that came before the conversation was opened, and announces only one that happens', async () => {
    serve(conversationOf([turnOf('failed_model')]))
    await load(`/chat/${CONV}`)
    expect(wrapper.get(hook('chat-failure')).attributes('role')).toBeUndefined()
    wrapper.unmount()

    const frames = framesOf('failed_model')
    serve(conversationOf([turnOf('failed_model', 3)]))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    await load(`/chat/${CONV}`)
    stream.send(...frames.slice(3))
    stream.end()
    await settle()
    expect(wrapper.get(hook('chat-failure')).attributes('role')).toBe('alert')
  })

  it('says a refusal under the composer, in words of its own when it knows the code', async () => {
    serve(conversationOf([], { id: CONV }))
    await load(`/chat/${CONV}`)
    const { ChatApiError } = await import('../api')
    vi.mocked(startTurn).mockRejectedValue(
      new ChatApiError(409, 'perimeter_empty', 'Nothing to read', { reason: 'tag_gone' }),
    )
    await ask('Anything?')
    const refusal = wrapper.get(hook('chat-refusal'))
    expect(refusal.attributes('data-code')).toBe('perimeter_empty')
    expect(refusal.text()).not.toBe('Nothing to read')
    expect(turnStatus()).toEqual([])
  })
})

describe('ChatPage, the perimeter between two turns', () => {
  const overLibrary = turnOf('find_library')
  const overManual = second(turnOf('mismatch_and_figures'))

  it('draws a divider naming the change where two turns asked over different perimeters', async () => {
    serve(conversationOf([overLibrary, overManual]))
    await load(`/chat/${CONV}`)
    const dividers = wrapper.findAll(hook('chat-perimeter-divider'))
    expect(dividers).toHaveLength(1)
    expect(dividers[0].text()).toMatch(/11 documents/)
    expect(dividers[0].text()).toContain('manual.pdf')
    // It stands between the two turns.
    const order = wrapper
      .findAll(`${hook('chat-turn')}, ${hook('chat-perimeter-divider')}`)
      .map((node) => node.attributes('data-e2e'))
    expect(order).toEqual(['chat-turn', 'chat-perimeter-divider', 'chat-turn'])
  })

  it('draws none between two turns over the same perimeter', async () => {
    serve(conversationOf([turnOf('one_document'), second(turnOf('mismatch_and_figures'))]))
    await load(`/chat/${CONV}`)
    expect(wrapper.findAll(hook('chat-perimeter-divider'))).toHaveLength(0)
  })

  it('writes the change in the thread as soon as the perimeter is chosen, before the next question', async () => {
    const detail = conversationOf([turnOf('one_document')])
    serve(detail)
    await load(`/chat/${CONV}`)
    expect(wrapper.findAll(hook('chat-perimeter-divider'))).toHaveLength(0)
    vi.mocked(updateConversation).mockResolvedValue({
      id: detail.id,
      title: detail.title,
      perimeter: { kind: 'tag', tag: 'heat-pump' },
      perimeterLabel: 'heat-pump',
      createdAt: detail.createdAt,
      updatedAt: detail.updatedAt,
    })
    await wrapper.get(hook('chat-perimeter-menu')).trigger('click')
    await flushPromises()
    await wrapper.get(hook('chat-perimeter-tag')).trigger('click')
    await flushPromises()
    expect(updateConversation).toHaveBeenCalledWith(CONV, {
      perimeter: { kind: 'tag', tag: 'heat-pump' },
    })
    const divider = wrapper.get(hook('chat-perimeter-divider'))
    expect(divider.attributes('data-pending')).toBe('true')
    expect(divider.text()).toContain('manual.pdf')
    expect(divider.text()).toContain('heat-pump · 2 documents')
    expect(wrapper.get(hook('chat-perimeter-menu')).attributes('data-kind')).toBe('tag')
    expect(wrapper.get(hook('chat-perimeter-menu')).attributes('data-size')).toBe('2')
  })

  it('shows in the rail the turn whose question is picked', async () => {
    serve(conversationOf([overLibrary, overManual]))
    await load(`/chat/${CONV}`)
    const labels = () => wrapper.findAll(hook('chat-staff')).map((s) => s.attributes('data-label'))
    expect(labels()).toEqual(['D1'])
    const questions = wrapper.findAll(hook('chat-question'))
    expect(questions.map((q) => q.attributes('aria-pressed'))).toEqual(['false', 'true'])
    await questions[0].trigger('click')
    expect(labels()).toEqual(['D1', 'D2', 'D3'])
  })
})

describe('ChatPage, the margin of clippings', () => {
  const clips = () => wrapper.findAll(hook('chat-clip')).map((clip) => clip.attributes('data-n'))
  const mode = () => wrapper.get(hook('chat-margin-toggle')).attributes('data-mode')
  const pick = (name: string) => wrapper.get(`${hook('chat-margin-mode')}[data-mode="${name}"]`)
  const lit = (name: string, cls: string) =>
    wrapper.findAll(hook(name)).map((item) => item.classes().includes(cls))
  /** An answer with a solid citation, then one to check. */
  async function opened() {
    serve(conversationOf([mixedTurn()]))
    await load(`/chat/${CONV}`)
  }

  it('is closed when a conversation opens', async () => {
    await opened()
    expect(mode()).toBe('none')
    expect(clips()).toEqual([])
    expect(wrapper.find(hook('chat-margin')).exists()).toBe(false)
    expect(wrapper.find(hook('chat-page-unfolded')).exists()).toBe(false)
    expect(pick('none').attributes('aria-pressed')).toBe('true')
  })

  it('has one control for all the clippings, those to check, or none', async () => {
    await opened()
    expect(wrapper.findAll(hook('chat-margin-mode'))).toHaveLength(3)
    await pick('all').trigger('click')
    expect(clips()).toEqual(['1', '2'])
    expect(pick('all').attributes('aria-pressed')).toBe('true')
    await pick('uncertain').trigger('click')
    expect(clips()).toEqual(['2'])
    await pick('none').trigger('click')
    expect(clips()).toEqual([])
  })

  it('cannot ask for the clippings to check when nothing is to check', async () => {
    serve(conversationOf([turnOf('answer_two_documents')]))
    await load(`/chat/${CONV}`)
    expect(pick('uncertain').attributes('disabled')).toBeDefined()
    expect(wrapper.find(hook('chat-summary-check')).exists()).toBe(false)
  })

  it('opens exactly the clippings to check from their count in the summary line', async () => {
    await opened()
    await wrapper.findAll(hook('chat-cite'))[0].trigger('click')
    expect(clips()).toEqual(['1'])
    await wrapper.get(hook('chat-summary-check')).trigger('click')
    expect(mode()).toBe('uncertain')
    expect(clips()).toEqual(['2'])
    expect(wrapper.findAll(`${hook('chat-clip')}[data-certainty="solid"]`)).toHaveLength(0)
  })

  it('brings the clipping of a citation picked in the answer, and takes it back', async () => {
    await opened()
    const second = wrapper.findAll(hook('chat-cite'))[1]
    await second.trigger('click')
    expect(clips()).toEqual(['2'])
    expect(mode()).toBe('none')
    await second.trigger('click')
    expect(clips()).toEqual([])
  })

  it('lights a citation in the three places at once, from any of them, and lets go', async () => {
    await opened()
    await pick('all').trigger('click')
    // From its mark in the answer: its clipping and its number on the staff.
    await wrapper.findAll(hook('chat-cite'))[1].trigger('mouseenter')
    expect(lit('chat-clip', 'clip--lit')).toEqual([false, true])
    expect(lit('chat-staff-cite', 'cite--focus')).toEqual([false, true])
    await wrapper.findAll(hook('chat-cite'))[1].trigger('mouseleave')
    expect(lit('chat-clip', 'clip--lit')).toEqual([false, false])
    // And back, from its clipping: its mark in the answer and on the staff.
    await wrapper.findAll(hook('chat-clip'))[1].trigger('mouseenter')
    expect(lit('chat-cite', 'cite--focus')).toEqual([false, true])
    expect(lit('chat-staff-cite', 'cite--focus')).toEqual([false, true])
    await wrapper.findAll(hook('chat-clip'))[1].trigger('mouseleave')
    // From the staff, with the keyboard.
    await wrapper.findAll(hook('chat-staff-cite'))[0].trigger('focus')
    expect(lit('chat-clip', 'clip--lit')).toEqual([true, false])
    expect(lit('chat-cite', 'cite--focus')).toEqual([true, false])
  })

  it('unfolds the page of a clipping in a column of its own, in the place of the margin, and folds it back', async () => {
    await opened()
    await pick('all').trigger('click')
    await wrapper.findAll(hook('chat-clip'))[1].trigger('click')
    await flushPromises()

    const page = wrapper.get(hook('chat-page-unfolded'))
    expect(page.get(hook('chat-page-cite')).attributes('data-n')).toBe('2')
    expect(page.find(hook('scene-stub')).exists()).toBe(true)
    // Beside the thread and the rail, never inside nor over them.
    const body = wrapper.get('.chat-body')
    expect(body.classes()).toContain('chat-body--page')
    expect(Array.from(body.element.children)).toContain(page.element)
    expect(wrapper.get('.note').element.contains(page.element)).toBe(false)
    expect(wrapper.get(hook('chat-rail')).classes()).toContain('rail--compact')
    // The clippings fold away while the page is there; the control keeps its choice.
    expect(clips()).toEqual([])
    expect(mode()).toBe('all')
    expect(wrapper.find(hook('chat-answer')).exists()).toBe(true)

    // A citation picked now moves the page to it; the arrows step through the turn.
    await wrapper.findAll(hook('chat-cite'))[0].trigger('click')
    expect(page.get(hook('chat-page-cite')).attributes('data-n')).toBe('1')
    await page.get(hook('chat-page-next')).trigger('click')
    expect(page.get(hook('chat-page-cite')).attributes('data-n')).toBe('2')
    await page.get(hook('chat-page-next')).trigger('click')
    expect(page.get(hook('chat-page-cite')).attributes('data-n')).toBe('1')

    await page.get(hook('chat-page-close')).trigger('click')
    expect(wrapper.find(hook('chat-page-unfolded')).exists()).toBe(false)
    expect(clips()).toEqual(['1', '2'])
    expect(wrapper.get(hook('chat-rail')).classes()).not.toContain('rail--compact')
  })

  it('gives the focus back to the clipping that unfolded the page when the page folds', async () => {
    await opened()
    await pick('all').trigger('click')
    await wrapper.findAll(hook('chat-clip'))[1].trigger('click')
    await flushPromises()
    const page = wrapper.get(hook('chat-page-unfolded'))
    await page.get(hook('chat-page-next')).trigger('click')

    await page.get(hook('chat-page-close')).trigger('click')
    await flushPromises()

    const focused = document.activeElement as HTMLElement
    expect(focused.getAttribute('data-e2e')).toBe('chat-clip-open')
    expect(focused.closest(hook('chat-clip'))?.getAttribute('data-n')).toBe('2')
  })

  it('closes with the conversation: the next one opens with no clipping and no page', async () => {
    await opened()
    await pick('all').trigger('click')
    await wrapper.findAll(hook('chat-clip'))[0].trigger('click')
    serve(conversationOf([turnOf('answer_two_documents')], { id: 'conv-2' }))
    await router.push('/chat/conv-2')
    await flushPromises()
    expect(wrapper.find(hook('chat-page-unfolded')).exists()).toBe(false)
    expect(clips()).toEqual([])
    expect(mode()).toBe('none')
  })
})

describe('ChatPage, a citation whose document was edited since', () => {
  const anchor = () => wrapper.get(hook('chat-anchor'))
  const allClips = () => wrapper.get(`${hook('chat-margin-mode')}[data-mode="all"]`)

  it('says so on the clipping, with nothing to check until someone looks', async () => {
    serve(conversationOf([staleOf('changed').stale]))
    await load(`/chat/${CONV}`)
    // With the margin closed nothing tells it apart: it is not uncertain.
    expect(wrapper.get(hook('chat-cite')).attributes('data-certainty')).toBe('solid')
    expect(wrapper.get(hook('chat-summary')).attributes('data-uncertain')).toBe('0')
    await allClips().trigger('click')
    expect(anchor().attributes('data-state')).toBe('edited')
    // It looks again for every citation of the answer, as the server does, and says so.
    const control = wrapper.get(hook('chat-recheck'))
    expect(control.text()).toMatch(/réponse/)
    expect(control.attributes('title')).toMatch(/toutes les citations de cette réponse/)
    expect(recheckTurn).not.toHaveBeenCalled()
  })

  it('re-checks on demand: the passage changed, the citation turns hollow everywhere and keeps its sentence', async () => {
    const { stale, recheck, rechecked } = staleOf('changed')
    serve(conversationOf([stale]))
    vi.mocked(recheckTurn).mockResolvedValue(recheck)
    await load(`/chat/${CONV}`)
    await allClips().trigger('click')

    await wrapper.get(hook('chat-recheck')).trigger('click')
    await flushPromises()

    expect(recheckTurn).toHaveBeenCalledWith(TURN)
    expect(anchor().attributes('data-status')).toBe('changed')
    expect(wrapper.find(hook('chat-recheck')).exists()).toBe(false)
    // Asking to look again did not unfold the page.
    expect(wrapper.find(hook('chat-page-unfolded')).exists()).toBe(false)
    for (const name of ['chat-cite', 'chat-staff-cite', 'chat-clip']) {
      expect(wrapper.get(hook(name)).attributes('data-certainty')).toBe('uncertain')
    }
    expect(wrapper.get(hook('chat-cite')).text()).toBe('1?')
    expect(wrapper.get(hook('chat-summary')).attributes('data-uncertain')).toBe('1')
    expect(wrapper.get(hook('chat-summary')).attributes('data-solid')).toBe('0')
    expect(wrapper.get(hook('chat-reason')).attributes('data-reason')).toBe('changed_since')
    expect(wrapper.get(hook('chat-key-reason')).attributes('data-reason')).toBe('changed_since')
    expect(wrapper.get(hook('chat-clip-quote')).text()).toBe(
      'Replace the water filter every six months.',
    )

    // A reload shows the same, without asking again: the server kept what it found.
    wrapper.unmount()
    serve(conversationOf([rechecked]))
    await load(`/chat/${CONV}`)
    await allClips().trigger('click')
    expect(anchor().attributes('data-status')).toBe('changed')
    expect(wrapper.get(hook('chat-cite')).attributes('data-certainty')).toBe('uncertain')
    expect(recheckTurn).toHaveBeenCalledTimes(1)
  })

  it('says a passage found elsewhere moved, and leads to where it is now', async () => {
    const { stale, recheck } = staleOf('moved')
    serve(conversationOf([stale]))
    vi.mocked(recheckTurn).mockResolvedValue(recheck)
    await load(`/chat/${CONV}`)
    await allClips().trigger('click')
    await wrapper.get(hook('chat-recheck')).trigger('click')
    await flushPromises()

    expect(anchor().attributes('data-status')).toBe('moved')
    expect(wrapper.get(hook('chat-cite')).attributes('data-certainty')).toBe('solid')
    await wrapper.get(hook('chat-clip')).trigger('click')
    await flushPromises()
    const studio = wrapper.getComponent(hook('chat-page-studio') as never)
    expect(studio.attributes('href')).toMatch(/\/analyses\/analysis-manual\?/)
    expect(decodeURIComponent(studio.attributes('href') ?? '')).toContain('ref=#/texts/7&page=2')
  })

  it('says a refusal of the server under the composer, and keeps the offer', async () => {
    const { ChatApiError } = await import('../api')
    serve(conversationOf([staleOf('changed').stale]))
    vi.mocked(recheckTurn).mockRejectedValue(
      new ChatApiError(404, 'turn_not_found', 'Turn not found'),
    )
    await load(`/chat/${CONV}`)
    await allClips().trigger('click')
    await wrapper.get(hook('chat-recheck')).trigger('click')
    await flushPromises()
    expect(wrapper.get(hook('chat-refusal')).attributes('data-code')).toBe('turn_not_found')
    expect(wrapper.get(hook('chat-recheck')).attributes('disabled')).toBeUndefined()
  })
})

describe('ChatPage, accessibility', () => {
  it('has no violation on a clipping that offers to look for its passage again', async () => {
    serve(conversationOf([staleOf('changed').stale]))
    await load(`/chat/${CONV}`)
    await wrapper.get(`${hook('chat-margin-mode')}[data-mode="all"]`).trigger('click')
    expect(wrapper.find(hook('chat-recheck')).exists()).toBe(true)
    const results = await axe.run(wrapper.element, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
  })

  it('has no violation with the margin open on citations to check', async () => {
    serve(conversationOf([turnOf('mismatch_and_figures')]))
    await load(`/chat/${CONV}`)
    await wrapper.get(`${hook('chat-margin-mode')}[data-mode="all"]`).trigger('click')
    const results = await axe.run(wrapper.element, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
  })

  it('has no violation on a finished answer with citations to check', async () => {
    serve(conversationOf([turnOf('mismatch_and_figures')]))
    await load(`/chat/${CONV}`)
    const results = await axe.run(wrapper.element, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
  })
})
