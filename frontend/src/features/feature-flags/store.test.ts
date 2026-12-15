import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useFeatureFlagStore } from './store'

const mockApiFetch = vi.fn()
vi.mock('../../shared/api/http', () => ({
  apiFetch: (...args: unknown[]) => mockApiFetch(...args),
}))

describe('useFeatureFlagStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockApiFetch.mockReset()
  })

  it('starts unloaded with flags disabled', () => {
    const store = useFeatureFlagStore()
    expect(store.loaded).toBe(false)
    expect(store.isEnabled('chunking')).toBe(false)
    expect(store.isEnabled('disclaimer')).toBe(false)
  })

  it('enables chunking when engine is local', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.engine).toBe('local')
    expect(store.loaded).toBe(true)
    expect(store.isEnabled('chunking')).toBe(true)
  })

  it('enables chunking when engine is remote', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'remote' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.engine).toBe('remote')
    expect(store.isEnabled('chunking')).toBe(true)
  })

  it('enables disclaimer when deploymentMode is huggingface', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      deploymentMode: 'huggingface',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.deploymentMode).toBe('huggingface')
    expect(store.isEnabled('disclaimer')).toBe(true)
  })

  it('disables disclaimer when deploymentMode is self-hosted', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      deploymentMode: 'self-hosted',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('disclaimer')).toBe(false)
  })

  it('defaults deploymentMode to self-hosted when missing', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.deploymentMode).toBe('self-hosted')
    expect(store.isEnabled('disclaimer')).toBe(false)
  })

  it('reads maxFileSizeMb from health response', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', maxFileSizeMb: 100 })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.maxFileSizeMb).toBe(100)
  })

  it('defaults maxFileSizeMb to 0 when missing', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.maxFileSizeMb).toBe(0)
  })

  it('enables ingestion when ingestionAvailable is true', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ingestionAvailable: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.ingestionAvailable).toBe(true)
    expect(store.isEnabled('ingestion')).toBe(true)
  })

  it('disables ingestion when ingestionAvailable is false', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ingestionAvailable: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.ingestionAvailable).toBe(false)
    expect(store.isEnabled('ingestion')).toBe(false)
  })

  it('defaults ingestionAvailable to false when missing', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.ingestionAvailable).toBe(false)
    expect(store.isEnabled('ingestion')).toBe(false)
  })

  it('offers Ask at the level the backend says', async () => {
    for (const askLevel of ['find', 'answer'] as const) {
      setActivePinia(createPinia())
      mockApiFetch.mockResolvedValue({
        status: 'ok',
        engine: 'local',
        askMode: 'visible',
        askLevel,
      })
      const store = useFeatureFlagStore()
      await store.load()
      expect(store.askLevel).toBe(askLevel)
      expect(store.isEnabled('askPanel')).toBe(true)
    }
  })

  it('knows when the answers are written outside the machine (#464)', async () => {
    const health = { status: 'ok', engine: 'local', askMode: 'visible', askLevel: 'answer' }
    mockApiFetch.mockResolvedValue({ ...health, askRemote: 'Anthropic' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.askRemote).toBe('Anthropic')

    // An older backend says nothing: its model is local.
    setActivePinia(createPinia())
    mockApiFetch.mockResolvedValue(health)
    const older = useFeatureFlagStore()
    await older.load()
    expect(older.askRemote).toBeNull()
  })

  it('offers no Ask panel when the backend can do nothing, though Ask is shown', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      askMode: 'visible',
      askLevel: 'off',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.askLevel).toBe('off')
    expect(store.isEnabled('askPanel')).toBe(false)
    // Its section in Settings stays reachable: that is where a model is set.
    expect(store.isEnabled('ask')).toBe(true)
  })

  it('finds sections without a model', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      askMode: 'visible',
      askLevel: 'find',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.askLevel).toBe('find')
    expect(store.isEnabled('askPanel')).toBe(true)
  })

  it('decides from askLevel alone: off when health says nothing', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const silent = useFeatureFlagStore()
    await silent.load()
    expect(silent.askLevel).toBe('off')
    expect(silent.isEnabled('askPanel')).toBe(false)
    expect('reasoningAvailable' in silent).toBe(false)
  })

  it('hides Ask when askMode is hidden, whatever the level', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      askLevel: 'answer',
      askMode: 'hidden',
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.askVisible).toBe(false)
    expect(store.isEnabled('ask')).toBe(false)
    expect(store.isEnabled('askPanel')).toBe(false)
  })

  it('reads a missing askMode as visible, as an older backend behaved', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', askLevel: 'answer' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.askVisible).toBe(true)
    expect(store.isEnabled('ask')).toBe(true)
  })

  it('keeps Ask hidden until health has loaded', () => {
    const store = useFeatureFlagStore()
    expect(store.isEnabled('ask')).toBe(false)
  })

  it('keeps the Ask panel away until health has loaded', () => {
    const store = useFeatureFlagStore()
    expect(store.isEnabled('askPanel')).toBe(false)
    expect(store.askLevel).toBe('off')
  })

  it('reload re-fetches health and follows the Ask level (#317)', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', askLevel: 'find' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.askLevel).toBe('find')

    // A runtime-config write connected a model: reload must not be
    // memoized away like load() is.
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      askLevel: 'answer',
    })
    await store.reload()

    expect(mockApiFetch).toHaveBeenCalledTimes(2)
    expect(store.askLevel).toBe('answer')
  })

  it('handles health endpoint failure gracefully', async () => {
    mockApiFetch.mockRejectedValue(new Error('Network error'))
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.loaded).toBe(true)
    expect(store.error).toBe('Network error')
    expect(store.isEnabled('chunking')).toBe(false)
    expect(store.isEnabled('disclaimer')).toBe(false)
    expect(store.isEnabled('analysisEditor')).toBe(false)
  })

  // 0.6.1 — Surface master flags (#257).
  it('exposes studioMode / ragPipeline master flags from /api/health', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      studioModeEnabled: true,
      ragPipelineEnabled: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('studioMode')).toBe(true)
    expect(store.isEnabled('ragPipeline')).toBe(false)
  })

  it('defaults studio off, rag pipeline on when /api/health omits the fields', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('studioMode')).toBe(false)
    expect(store.isEnabled('ragPipeline')).toBe(true)
  })

  it('sub-flags require ragPipeline enabled', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ragPipelineEnabled: false,
      inspectModeEnabled: true,
      linkedModeEnabled: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('inspectMode')).toBe(false)
    expect(store.isEnabled('linkedMode')).toBe(false)
  })

  // 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257).
  it('exposes inspectMode / linkedMode flags from /api/health', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ragPipelineEnabled: true,
      inspectModeEnabled: false,
      linkedModeEnabled: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('inspectMode')).toBe(false)
    expect(store.isEnabled('linkedMode')).toBe(true)
  })

  it('offers the sample document only when the backend says it ships one', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('sampleDocument')).toBe(false)

    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', sampleDocumentEnabled: true })
    await store.reload()
    expect(store.isEnabled('sampleDocument')).toBe(true)
  })

  it('exposes the independent analysis editor flag from /api/health', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ragPipelineEnabled: false,
      analysisEditorEnabled: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('analysisEditor')).toBe(false)

    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      ragPipelineEnabled: false,
      analysisEditorEnabled: true,
    })
    await store.reload()
    expect(store.isEnabled('analysisEditor')).toBe(true)
  })

  it('uses safe defaults when /api/health omits feature flags', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(store.isEnabled('inspectMode')).toBe(true)
    expect(store.isEnabled('linkedMode')).toBe(true)
    expect(store.isEnabled('analysisEditor')).toBe(false)
  })

  it('getModeFlags() maps backend flags to current DocMode keys (#264 / #225)', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      inspectModeEnabled: true,
      linkedModeEnabled: false,
      ingestionAvailable: true,
    })
    const store = useFeatureFlagStore()
    await store.load()
    // inspect_mode_enabled gates Parse, linked_mode_enabled gates Chunk.
    // Ingest is always navigable (#225) — the view itself surfaces
    // whether push actions are available.
    expect(store.getModeFlags()).toEqual({ parse: true })
  })

  it('getModeFlags() only exposes the Parse workspace mode', async () => {
    mockApiFetch.mockResolvedValue({
      status: 'ok',
      engine: 'local',
      inspectModeEnabled: true,
      linkedModeEnabled: true,
      ingestionAvailable: false,
    })
    const store = useFeatureFlagStore()
    await store.load()
    // The tab opens regardless; the empty-state inside informs the user.
    expect(store.getModeFlags()).toEqual({ parse: true })
  })

  // load() is now called from two places — main.ts (eager warm-up) and
  // the router beforeEach guard. They must share one in-flight HTTP call
  // and a fully-loaded store must short-circuit subsequent load() calls
  // entirely. Without the dedupe each first navigation would race a
  // second /api/health fetch.
  it('dedupes concurrent load() calls — single in-flight /api/health', async () => {
    let resolveHealth: (value: unknown) => void = () => {}
    mockApiFetch.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveHealth = resolve
        }),
    )
    const store = useFeatureFlagStore()
    const p1 = store.load()
    const p2 = store.load()
    expect(mockApiFetch).toHaveBeenCalledTimes(1)
    resolveHealth({ status: 'ok', engine: 'local' })
    await Promise.all([p1, p2])
    expect(store.loaded).toBe(true)
  })

  it('returns immediately without re-fetching once loaded', async () => {
    mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local' })
    const store = useFeatureFlagStore()
    await store.load()
    expect(mockApiFetch).toHaveBeenCalledTimes(1)
    await store.load()
    expect(mockApiFetch).toHaveBeenCalledTimes(1)
  })
  describe('chat (#483)', () => {
    const health = (over: Record<string, unknown>) => ({ status: 'ok', engine: 'local', ...over })

    it('is off on a backend that says nothing of Chat', async () => {
      mockApiFetch.mockResolvedValue(health({}))
      const store = useFeatureFlagStore()
      await store.load()
      expect(store.chatVisible).toBe(false)
      expect(store.isEnabled('chat')).toBe(false)
    })

    it('is off while CHAT_MODE hides it, whatever it could do', async () => {
      mockApiFetch.mockResolvedValue(health({ chatMode: 'hidden', chatLevel: 'answer' }))
      const store = useFeatureFlagStore()
      await store.load()
      expect(store.isEnabled('chat')).toBe(false)
    })

    it('is off where no turn can run, even shown', async () => {
      mockApiFetch.mockResolvedValue(health({ chatMode: 'visible', chatLevel: 'off' }))
      const store = useFeatureFlagStore()
      await store.load()
      expect(store.isEnabled('chat')).toBe(false)
    })

    it.each(['find', 'answer'])('is on when shown at level %s', async (chatLevel) => {
      mockApiFetch.mockResolvedValue(health({ chatMode: 'visible', chatLevel }))
      const store = useFeatureFlagStore()
      await store.load()
      expect(store.isEnabled('chat')).toBe(true)
      expect(store.chatLevel).toBe(chatLevel)
    })
  })
})
