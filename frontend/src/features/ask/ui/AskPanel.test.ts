// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { flushPromises, mount, RouterLinkStub, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'
import { useAuthStore } from '@/features/auth'
import { deleteAskThread, fetchAskThread, streamAsk } from '../api'
import { useAskStore } from '../store'
import type { AskCandidate, AskCitation, AskEvent, AskRead, AskRequest, AskTurn } from '../types'
import AskPanel from './AskPanel.vue'

vi.mock('../api', () => ({
  fetchAskThread: vi.fn(),
  deleteAskThread: vi.fn(),
  streamAsk: vi.fn(),
}))

const hook = (name: string) => `[data-e2e="${name}"]`

const SECTION: AskCandidate = {
  rank: 1,
  ref: '#/texts/41',
  title: '6.2 Main results',
  breadcrumb: '6 Experiments › 6.2 Main results',
  pageStart: 10,
  pageEnd: 11,
  estTokens: 640,
  score: 1,
  read: true,
  snippet: 'Table 5 reports the mean results of every model.',
}
const OTHER: AskCandidate = {
  rank: 2,
  ref: '#/texts/12',
  title: '3 Method',
  breadcrumb: '3 Method',
  pageStart: 4,
  pageEnd: 4,
  estTokens: 900,
  score: 0.4,
  read: false,
  snippet: 'We train each model on the same data.',
}
const READ: AskRead = {
  ref: '#/texts/41',
  title: '6.2 Main results',
  pageStart: 10,
  pageEnd: 11,
  tokens: 640,
  elementRefs: ['#/texts/41', '#/tables/4'],
}
const CITATION: AskCitation = {
  n: 1,
  ref: '#/tables/4',
  label: 'table',
  sectionRef: '#/texts/41',
  sectionTitle: '6.2 Main results',
  page: 11,
  bbox: null,
  quote: '4.21 [3.54, 4.86]',
  verified: true,
  marks: [{ page: 11, rect: [0.2, 0.3, 0.4, 0.32] }],
}
const SOURCES = {
  sectionsRead: 1,
  sectionsTotal: 31,
  tokensRead: 640,
  tokensTotal: 30200,
  percent: 2,
}
const OUTLINE = { headings: ['Abstract', 'Main results', 'References'], tablePages: [11] }

function turn(over: Partial<AskTurn> = {}): AskTurn {
  return {
    id: 't1',
    messageId: 'm1',
    question: 'What are the mean results?',
    scope: null,
    alsoRead: [],
    state: 'done',
    level: 'answer',
    confidence: 'ok',
    sectionCount: 31,
    candidates: [SECTION, OTHER],
    reads: [READ],
    round: 1,
    answer: 'The mean is 4.21 [3.54, 4.86] ⟦1⟧.',
    citations: [CITATION],
    sources: SOURCES,
    found: true,
    modelId: 'qwen3:4b',
    error: null,
    stopped: false,
    stale: false,
    ...over,
  }
}

const selection = (level: 'find' | 'answer'): AskEvent => ({
  event: 'selection',
  data: {
    messageId: 'm1',
    level,
    confidence: 'ok',
    sectionCount: 31,
    scope: null,
    candidates: [SECTION, OTHER],
  },
})

/** A stream held open: the test hands over its events, then ends it. */
function openStream() {
  const stream = {
    request: null as AskRequest | null,
    emit: (_event: AskEvent): void => {},
    end: (): void => {},
  }
  vi.mocked(streamAsk).mockImplementationOnce((_id, request, onEvent, signal) => {
    stream.request = request
    stream.emit = onEvent
    return new Promise<void>((resolve, reject) => {
      stream.end = resolve
      signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
    })
  })
  return stream
}

let pinia: Pinia

/** The panel on an analysis whose thread holds `turns`. */
function mountPanel(turns: AskTurn[] = [], props: Record<string, unknown> = {}): VueWrapper {
  const store = useAskStore(pinia)
  store.analysisId = 'a1'
  store.turns = turns
  return mount(AskPanel, {
    props: { level: 'answer', scope: null, outline: OUTLINE, pageCount: 12, ready: true, ...props },
    global: { plugins: [pinia], stubs: { RouterLink: RouterLinkStub } },
    attachTo: document.body,
  })
}

async function type(wrapper: VueWrapper, question: string): Promise<void> {
  await wrapper.get(hook('ask-composer-input')).setValue(question)
}
async function send(wrapper: VueWrapper, question: string): Promise<void> {
  await type(wrapper, question)
  await wrapper.get(hook('ask-run-btn')).trigger('submit')
  await flushPromises()
}

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  vi.mocked(fetchAskThread).mockReset()
  vi.mocked(deleteAskThread).mockReset()
  vi.mocked(streamAsk).mockReset()
})
afterEach(() => {
  document.body.innerHTML = ''
})

describe('AskPanel, before the first question', () => {
  it('invites to ask, with questions this document can answer', async () => {
    const wrapper = mountPanel()
    expect(wrapper.get(hook('ask-panel')).attributes('data-level')).toBe('answer')
    expect(wrapper.find(hook('ask-invitation')).exists()).toBe(true)
    expect(wrapper.findAll(hook('ask-starter')).map((starter) => starter.text())).toEqual([
      'Que montre le tableau de la page 11 ?',
      'Résumer « Main results »',
      'De quoi parle ce document ?',
    ])
    expect(wrapper.get(hook('ask-clear')).attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('asks a starter question about the whole document, whatever is selected', async () => {
    const stream = openStream()
    const wrapper = mountPanel([], { scope: { ref: '#/texts/41', title: '6.2 Main results' } })
    await wrapper.findAll(hook('ask-starter'))[2].trigger('click')
    await flushPromises()
    expect(stream.request).toEqual({ question: 'De quoi parle ce document ?' })
    expect(wrapper.find(hook('ask-invitation')).exists()).toBe(false)
    expect(wrapper.get(hook('ask-question')).text()).toBe('De quoi parle ce document ?')
    wrapper.unmount()
  })

  it('says what it does where no model writes', () => {
    const wrapper = mountPanel([], { level: 'find' })
    expect(wrapper.get(hook('ask-panel')).attributes('data-level')).toBe('find')
    expect(wrapper.get(hook('ask-panel')).text()).toContain('sans modèle')
    expect(wrapper.get(hook('ask-invitation')).text()).toContain('retrouve les sections')
    wrapper.unmount()
  })

  it('says nothing of Anthropic while the model is local', () => {
    const wrapper = mountPanel()
    expect(wrapper.find(hook('ask-remote-notice')).exists()).toBe(false)
    expect(wrapper.get(hook('ask-panel')).text()).toContain('modèle local')
    wrapper.unmount()
  })

  it('says that what it reads is sent out when Claude answers (#464)', () => {
    const wrapper = mountPanel([], { remote: 'Anthropic' })
    expect(wrapper.get(hook('ask-remote-notice')).text()).toContain('envoyés à Anthropic')
    expect(wrapper.get(hook('ask-panel')).text()).toContain('Claude')
    expect(wrapper.get(hook('ask-panel')).text()).not.toContain('modèle local')
    wrapper.unmount()

    const openai = mountPanel([], { remote: 'OpenAI' })
    expect(openai.get(hook('ask-remote-notice')).text()).toContain('envoyés à OpenAI')
    expect(openai.get(hook('ask-panel')).text()).not.toContain('Claude')
    openai.unmount()
  })

  it('takes no question while the document is not there', async () => {
    const wrapper = mountPanel([], { ready: false })
    expect(wrapper.get(hook('ask-composer-input')).attributes('disabled')).toBeDefined()
    expect(wrapper.get(hook('ask-starter')).attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('closes from its own button', async () => {
    const wrapper = mountPanel()
    await wrapper.get(hook('ask-close')).trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('AskPanel, a turn', () => {
  it('shows the question at once, says what is being read, and writes the answer as it comes', async () => {
    const stream = openStream()
    const wrapper = mountPanel()
    // The send button waits for a question.
    expect(wrapper.get(hook('ask-run-btn')).attributes('disabled')).toBeDefined()
    await send(wrapper, 'What are the mean results?')

    const card = wrapper.get(hook('ask-turn'))
    expect(card.attributes('data-state')).toBe('running')
    expect(card.attributes('data-level')).toBeUndefined()
    expect(card.attributes('data-found')).toBeUndefined()
    expect(wrapper.get(hook('ask-question')).text()).toBe('What are the mean results?')
    expect(wrapper.get(hook('ask-strip-status')).text()).toBe('Recherche des sections…')
    // While it runs, the button stops it; the field is empty again.
    expect(wrapper.find(hook('ask-run-btn')).exists()).toBe(false)
    expect(wrapper.find(hook('ask-stop')).exists()).toBe(true)
    expect((wrapper.get(hook('ask-composer-input')).element as HTMLTextAreaElement).value).toBe('')

    stream.emit(selection('answer'))
    await flushPromises()
    expect(card.attributes('data-level')).toBe('answer')
    expect(wrapper.get(hook('ask-strip-status')).text()).toBe('Ouverture des sections…')

    stream.emit({ event: 'read', data: READ })
    await flushPromises()
    expect(wrapper.get(hook('ask-strip-status')).text()).toBe('Lecture de 6.2 Main results…')
    expect(wrapper.get(hook('ask-strip')).findAll('.bar--read')).toHaveLength(1)

    stream.emit({ event: 'delta', data: { text: 'The mean is 4.21 [3.54, 4.86] ⟦' } })
    await flushPromises()
    // The mark the stream has not finished is held back.
    expect(wrapper.get(hook('ask-answer')).text()).toBe('The mean is 4.21 [3.54, 4.86]')
    expect(wrapper.get(hook('ask-strip-status')).text()).toBe('Rédaction de la réponse…')

    stream.emit({ event: 'delta', data: { text: '1⟧.' } })
    stream.emit({ event: 'citation', data: CITATION })
    stream.emit({ event: 'sources', data: SOURCES })
    stream.emit({
      event: 'done',
      data: {
        messageId: 'm1',
        found: true,
        answer: 'The mean is 4.21 [3.54, 4.86] ⟦1⟧.',
        modelId: 'qwen3:4b',
        durationMs: 10,
      },
    })
    stream.end()
    await flushPromises()

    expect(card.attributes('data-state')).toBe('done')
    expect(card.attributes('data-found')).toBe('true')
    expect(wrapper.get(hook('ask-strip-status')).text()).toBe(
      '1 section lue sur 31 · 2 % du document',
    )
    expect(wrapper.find(hook('ask-stop')).exists()).toBe(false)
    expect(wrapper.find(hook('ask-run-btn')).exists()).toBe(true)
    // The model that wrote is named in the header.
    expect(wrapper.get('.ask-model').text()).toBe('qwen3:4b')
    wrapper.unmount()
  })

  it('sends on Enter, and starts a new line on Shift+Enter', async () => {
    const stream = openStream()
    const wrapper = mountPanel()
    await type(wrapper, 'Why?')
    await wrapper
      .get(hook('ask-composer-input'))
      .trigger('keydown', { key: 'Enter', shiftKey: true })
    expect(streamAsk).not.toHaveBeenCalled()
    // A driver that sends the key without its name is understood by its code.
    await wrapper.get(hook('ask-composer-input')).trigger('keydown', { keyCode: 13 })
    await flushPromises()
    expect(stream.request).toEqual({ question: 'Why?' })
    wrapper.unmount()
  })

  it('stops the turn from the composer', async () => {
    openStream()
    const wrapper = mountPanel()
    await send(wrapper, 'Why?')
    await wrapper.get(hook('ask-stop')).trigger('click')
    await flushPromises()
    expect(wrapper.get(hook('ask-turn')).attributes('data-state')).toBe('done')
    expect(wrapper.get(hook('ask-strip-status')).text()).toContain('arrêté')
    expect(wrapper.find(hook('ask-run-btn')).exists()).toBe(true)
    wrapper.unmount()
  })

  it('says what went wrong', async () => {
    vi.mocked(streamAsk).mockRejectedValueOnce(new Error('503: Ask is off'))
    const wrapper = mountPanel()
    await send(wrapper, 'Why?')
    expect(wrapper.get(hook('ask-turn')).attributes('data-state')).toBe('error')
    expect(wrapper.get(hook('ask-error')).text()).toBe('503: Ask is off')
    wrapper.unmount()
  })

  it('clears the conversation', async () => {
    vi.mocked(deleteAskThread).mockResolvedValueOnce()
    const wrapper = mountPanel([turn()])
    await wrapper.get(hook('ask-clear')).trigger('click')
    await flushPromises()
    expect(deleteAskThread).toHaveBeenCalledWith('a1')
    expect(wrapper.find(hook('ask-turn')).exists()).toBe(false)
    expect(wrapper.find(hook('ask-invitation')).exists()).toBe(true)
    wrapper.unmount()
  })
})

describe('AskPanel, an answer and its sources', () => {
  it('sets the answer with its quoted words highlighted and its numbered marks', () => {
    const wrapper = mountPanel([turn()])
    const answer = wrapper.get(hook('ask-answer'))
    expect(answer.text()).toBe('The mean is 4.21 [3.54, 4.86] 1.')
    expect(answer.get('mark.pen').text()).toBe('4.21 [3.54, 4.86]')
    expect(answer.get('mark.pen').attributes('style')).toContain('--pen: #ffe14d')
    const mark = answer.get(hook('ask-cite'))
    expect(mark.attributes('data-n')).toBe('1')
    expect(mark.attributes('style')).toContain('--pen: #ffe14d')
    wrapper.unmount()
  })

  it('lists the sources: where they come from, their words, whether they were found', () => {
    const missing = {
      ...CITATION,
      n: 2,
      ref: '#/texts/44',
      label: 'text',
      page: 12,
      verified: false,
    }
    const wrapper = mountPanel([turn({ citations: [CITATION, missing] })])
    const [first, second] = wrapper.findAll(hook('ask-source'))
    expect(first.attributes()).toMatchObject({
      'data-n': '1',
      'data-verified': 'true',
      'data-ref': '#/tables/4',
    })
    expect(first.text()).toContain('Tableau · page 11')
    expect(first.text()).toContain('Vérifiée')
    expect(first.text()).toContain('« 4.21 [3.54, 4.86] »')
    expect(second.attributes()).toMatchObject({ 'data-n': '2', 'data-verified': 'false' })
    expect(second.text()).toContain('Texte · page 12')
    expect(second.text()).toContain('Introuvable dans le texte')
    // Each number keeps its pen.
    expect(second.attributes('style')).toContain('--pen: #ff9ec4')
    wrapper.unmount()
  })

  it('names a source without a page when the server gives none', () => {
    const placeless = { ...CITATION, page: null, marks: [] }
    const wrapper = mountPanel([turn({ citations: [placeless] })])
    const where = wrapper.get(hook('ask-source')).text()
    expect(where).toContain('Tableau')
    expect(where).not.toContain('page')
    wrapper.unmount()
  })

  it('points at a citation from its mark or from its source', async () => {
    const wrapper = mountPanel([turn()])
    const store = useAskStore(pinia)

    await wrapper.get(hook('ask-cite')).trigger('click')
    expect(wrapper.emitted('cite')).toEqual([[CITATION]])
    expect(store.focus).toMatchObject({ turnId: 't1', n: 1, tick: 1 })

    await wrapper.get(hook('ask-source')).trigger('click')
    expect(wrapper.emitted('cite')).toHaveLength(2)
    expect(store.focus?.tick).toBe(2)
    expect(wrapper.get(hook('ask-source')).classes()).toContain('source--focus')
    wrapper.unmount()
  })

  it('shows on the page the turn whose citation was pointed at', async () => {
    const older = turn({ id: 't0', question: 'First?' })
    const wrapper = mountPanel([older, turn()])
    const store = useAskStore(pinia)
    expect(store.activeTurn?.id).toBe('t1')
    await wrapper.findAll(hook('ask-source'))[0].trigger('click')
    expect(store.activeTurn?.id).toBe('t0')
    expect(wrapper.findAll(hook('ask-turn'))[0].classes()).toContain('turn--active')
    wrapper.unmount()
  })

  it('leaves a mark without a citation waiting', () => {
    const wrapper = mountPanel([turn({ answer: 'It says so ⟦3⟧.' })])
    const mark = wrapper.get(hook('ask-cite'))
    expect(mark.attributes('data-n')).toBe('3')
    expect(mark.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('warns when the analysis was edited since the answer', () => {
    const wrapper = mountPanel([turn({ stale: true })])
    expect(wrapper.get(hook('ask-turn')).text()).toContain('L’analyse a été modifiée')
    wrapper.unmount()
  })

  it('opens the list of sections, and reads one more on demand', async () => {
    const stream = openStream()
    const scope = { ref: '#/texts/40', title: '6 Experiments' }
    const wrapper = mountPanel([turn({ scope, alsoRead: ['#/texts/30'] })])
    expect(wrapper.find(hook('ask-candidate')).exists()).toBe(false)

    const toggle = wrapper.get(hook('ask-candidates-toggle'))
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')

    const rows = wrapper.findAll(hook('ask-candidate'))
    expect(rows.map((row) => [row.attributes('data-ref'), row.attributes('data-read')])).toEqual([
      ['#/texts/41', 'true'],
      ['#/texts/12', 'false'],
    ])
    expect(rows[0].find(hook('ask-also-read')).exists()).toBe(false)
    expect(rows[0].text()).toContain('pages 10–11')
    expect(rows[1].text()).toContain('page 4')

    await rows[1].get(hook('ask-also-read')).trigger('click')
    await flushPromises()
    // The same question, in the same section, with one more section to read.
    expect(stream.request).toEqual({
      question: 'What are the mean results?',
      scopeRef: '#/texts/40',
      alsoRead: ['#/texts/30', '#/texts/12'],
    })
    expect(wrapper.findAll(hook('ask-turn'))).toHaveLength(2)
    wrapper.unmount()
  })

  it('goes to a section of the list', async () => {
    const wrapper = mountPanel([turn()])
    await wrapper.get(hook('ask-candidates-toggle')).trigger('click')
    const [read, other] = wrapper.findAll(hook('ask-candidate'))
    await read.get('.candidate-main').trigger('click')
    await other.get('.candidate-main').trigger('click')
    expect(wrapper.emitted('section')).toEqual([
      [READ],
      // Not read: the section is known by what the ranker said of it.
      [
        {
          ref: '#/texts/12',
          title: '3 Method',
          pageStart: 4,
          pageEnd: 4,
          tokens: 900,
          elementRefs: [],
        },
      ],
    ])
    wrapper.unmount()
  })

  it('has no detectable Axe violations, with an answer, its sources and its sections', async () => {
    const wrapper = mountPanel([turn({ confidence: 'low', stale: true })])
    await wrapper.get(hook('ask-candidates-toggle')).trigger('click')
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    const results = await axe.run(wrapper.element, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations).toEqual([])
    wrapper.unmount()
  })
})

describe('AskPanel, where no model writes', () => {
  const found = () =>
    turn({ level: 'find', answer: '', citations: [], modelId: null, candidates: [SECTION, OTHER] })

  it('shows the sections read as results, the words of the question pointed out', () => {
    const wrapper = mountPanel([found()], { level: 'find' })
    const card = wrapper.get(hook('ask-turn'))
    expect(card.attributes()).toMatchObject({ 'data-level': 'find', 'data-found': 'true' })
    expect(wrapper.find(hook('ask-answer')).exists()).toBe(false)

    // Only the sections read show; the others wait behind the toggle.
    const rows = wrapper.findAll(hook('ask-candidate'))
    expect(rows).toHaveLength(1)
    expect(rows[0].attributes()).toMatchObject({ 'data-ref': '#/texts/41', 'data-read': 'true' })
    expect(rows[0].text()).toContain('01')
    expect(rows[0].findAll('mark.hit').map((hit) => hit.text())).toEqual(['mean', 'results'])
    expect(card.text()).toContain('Aussi possibles : 3 Method')
    wrapper.unmount()
  })

  it('says that no model writes an answer, with the way to connect one', () => {
    const wrapper = mountPanel([found()], { level: 'find' })
    const note = wrapper.get(hook('ask-find-note'))
    expect(note.text()).toContain('Sans modèle pour rédiger, voici où le document en parle.')
    expect(note.getComponent(RouterLinkStub).props('to')).toEqual({ name: 'settings' })
    expect(note.getComponent(RouterLinkStub).text()).toBe('Brancher un modèle')
    wrapper.unmount()
  })

  it('goes to a section read, and offers the others to be read too', async () => {
    const stream = openStream()
    const wrapper = mountPanel([found()], { level: 'find' })
    await wrapper.get('.candidate-main').trigger('click')
    expect(wrapper.emitted('section')).toEqual([[READ]])

    await wrapper.get(hook('ask-candidates-toggle')).trigger('click')
    const rows = wrapper.findAll(hook('ask-candidate'))
    expect(rows.map((row) => row.attributes('data-read'))).toEqual(['true', 'false'])
    await rows[1].get(hook('ask-also-read')).trigger('click')
    await flushPromises()
    expect(stream.request).toEqual({
      question: 'What are the mean results?',
      alsoRead: ['#/texts/12'],
    })
    wrapper.unmount()
  })

  it('has no note while the turn still runs', async () => {
    const wrapper = mountPanel(
      [found(), turn({ id: 't2', level: 'find', state: 'running', found: null })],
      {
        level: 'find',
      },
    )
    expect(wrapper.findAll(hook('ask-find-note'))).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('AskPanel, when the document does not say', () => {
  const scope = { ref: '#/texts/41', title: '6.2 Main results' }
  const missed = (over: Partial<AskTurn> = {}) =>
    turn({
      found: false,
      confidence: 'low',
      answer: 'The sections read do not say who won.',
      citations: [],
      scope,
      ...over,
    })

  it('says so, and where else to look', () => {
    const wrapper = mountPanel([missed()])
    const card = wrapper.get(hook('ask-turn'))
    expect(card.attributes('data-found')).toBe('false')
    expect(wrapper.find(hook('ask-answer')).exists()).toBe(false)
    expect(wrapper.find(hook('ask-source')).exists()).toBe(false)
    const block = wrapper.get(hook('ask-not-found'))
    expect(block.text()).toContain('The sections read do not say who won.')
    expect(block.text()).toContain('Aller voir ailleurs')
    expect(wrapper.get(hook('ask-strip-status')).text()).toBe('1 section lue · rien à surligner')
    expect(card.text()).toContain('Peu sûr')
    expect(wrapper.findAll(hook('ask-widen')).map((button) => button.text())).toEqual([
      'Tout le document',
      '3 Method',
    ])
    wrapper.unmount()
  })

  it('asks again in the whole document', async () => {
    const stream = openStream()
    const wrapper = mountPanel([missed()])
    await wrapper.get(`${hook('ask-widen')}[data-scope="document"]`).trigger('click')
    await flushPromises()
    expect(stream.request).toEqual({ question: 'What are the mean results?' })
    wrapper.unmount()
  })

  it('asks again with a section it had not read', async () => {
    const stream = openStream()
    const wrapper = mountPanel([missed()])
    await wrapper.get(`${hook('ask-widen')}[data-ref="#/texts/12"]`).trigger('click')
    await flushPromises()
    expect(stream.request).toEqual({
      question: 'What are the mean results?',
      scopeRef: '#/texts/41',
      alsoRead: ['#/texts/12'],
    })
    wrapper.unmount()
  })

  it('has nowhere else to send to when everything offered was read, in the whole document', () => {
    const wrapper = mountPanel([missed({ scope: null, candidates: [SECTION] })])
    expect(wrapper.find(hook('ask-not-found')).exists()).toBe(true)
    expect(wrapper.find(hook('ask-widen')).exists()).toBe(false)
    wrapper.unmount()
  })

  it("says it in the reader's language, the model's own words beneath", () => {
    const wrapper = mountPanel([
      missed({ answer: 'The excerpts do not give the length of the guarantee.', scope: null }),
    ])
    const block = wrapper.get(hook('ask-not-found'))
    expect(block.text()).toContain('Les sections lues ne répondent pas à la question.')
    expect(wrapper.get(hook('ask-not-found-note')).text()).toBe(
      'The excerpts do not give the length of the guarantee.',
    )
    wrapper.unmount()
  })

  it('does not repeat the stock sentence of the server', () => {
    const wrapper = mountPanel([
      missed({ answer: 'The sections read do not answer this question.', scope: null }),
    ])
    expect(wrapper.find(hook('ask-not-found-note')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps the pen for words found in the document: a quote that was not is plain text', () => {
    const invented = { ...CITATION, n: 1, quote: 'a manual for a heat pump', verified: false }
    const answer = 'This is a manual for a heat pump ⟦1⟧.'
    const doubtful = mountPanel([turn({ answer, citations: [invented] })])
    expect(doubtful.get(hook('ask-answer')).find('mark').exists()).toBe(false)
    expect(doubtful.get(hook('ask-cite')).classes()).toContain('cite--unverified')
    doubtful.unmount()

    const sure = mountPanel([turn({ answer, citations: [{ ...invented, verified: true }] })])
    expect(sure.get(hook('ask-answer')).get('mark').text()).toBe('a manual for a heat pump')
    sure.unmount()
  })

  it('says how many sections were left out because their text cannot be read', () => {
    const wrapper = mountPanel([turn({ unreadableSections: 3 })])
    expect(wrapper.get(hook('ask-unreadable')).text()).toContain('3 section(s) écartée(s)')
    wrapper.unmount()
    const clean = mountPanel([turn()])
    expect(clean.find(hook('ask-unreadable')).exists()).toBe(false)
    clean.unmount()
  })

  it('says it in its own words where no model does', () => {
    const wrapper = mountPanel(
      [missed({ level: 'find', answer: '', reads: [], candidates: [], scope: null })],
      { level: 'find' },
    )
    expect(wrapper.get(hook('ask-not-found')).text()).toContain(
      'Aucune section du document ne semble en parler.',
    )
    wrapper.unmount()
  })
})

describe('AskPanel, the scope of a question', () => {
  const scope = { ref: '#/texts/41', title: '6.2 Main results' }

  it('asks in the whole document when nothing is selected', async () => {
    const stream = openStream()
    const wrapper = mountPanel()
    const chip = wrapper.get(hook('ask-scope'))
    expect(chip.attributes('data-scope')).toBe('document')
    expect(chip.text()).toBe('Tout le document')
    expect(wrapper.find(hook('ask-scope-clear')).exists()).toBe(false)
    await send(wrapper, 'Why?')
    expect(stream.request).toEqual({ question: 'Why?' })
    wrapper.unmount()
  })

  it('asks inside the section of the selected block', async () => {
    const stream = openStream()
    const wrapper = mountPanel([], { scope })
    const chip = wrapper.get(hook('ask-scope'))
    expect(chip.attributes('data-scope')).toBe('#/texts/41')
    expect(chip.text()).toBe('6.2 Main results')
    await send(wrapper, 'Why?')
    expect(stream.request).toEqual({ question: 'Why?', scopeRef: '#/texts/41' })
    // The question says where it was asked.
    expect(wrapper.get('.turn-scope').text()).toBe('6.2 Main results')
    wrapper.unmount()
  })

  it('goes back to the whole document when the section is sent away', async () => {
    const stream = openStream()
    const wrapper = mountPanel([], { scope })
    await wrapper.get(hook('ask-scope-clear')).trigger('click')
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe('document')
    await send(wrapper, 'Why?')
    expect(stream.request).toEqual({ question: 'Why?' })
    wrapper.unmount()
  })

  it('takes the section of another block selected afterwards, and the same one once selected again', async () => {
    const wrapper = mountPanel([], { scope })
    await wrapper.get(hook('ask-scope-clear')).trigger('click')

    await wrapper.setProps({ scope: { ref: '#/texts/12', title: '3 Method' } })
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe('#/texts/12')

    // Back on the section sent away: it stays away while the selection lasts.
    await wrapper.setProps({ scope })
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe('document')
    await wrapper.setProps({ scope: null })
    await wrapper.setProps({ scope })
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe('#/texts/41')
    wrapper.unmount()
  })
})

describe('AskPanel, permission gating', () => {
  it('shows ask-clear and keeps composer enabled for a viewer with document:read', async () => {
    vi.mocked(deleteAskThread).mockResolvedValueOnce()
    const authStore = useAuthStore(pinia)
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }

    const wrapper = mountPanel([turn()])

    const clearBtn = wrapper.find(hook('ask-clear'))
    expect(clearBtn.exists()).toBe(true)
    expect(clearBtn.attributes('disabled')).toBeUndefined()
    expect(wrapper.get(hook('ask-composer-input')).attributes('disabled')).toBeUndefined()

    await clearBtn.trigger('click')
    await flushPromises()
    expect(deleteAskThread).toHaveBeenCalledWith('a1')
    wrapper.unmount()
  })

  it('disables composer and hides ask-clear without document:read', async () => {
    const authStore = useAuthStore(pinia)
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_none',
      orgId: 'org-alpha',
      roles: [],
      permissions: ['settings:read'],
    }

    const wrapper = mountPanel([turn()])

    expect(wrapper.find(hook('ask-clear')).exists()).toBe(false)
    expect(wrapper.get(hook('ask-composer-input')).attributes('disabled')).toBeDefined()
    expect(wrapper.get(hook('ask-run-btn')).attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })
})
