import { describe, expect, it } from 'vitest'
import {
  LOCAL_FIELDS,
  buildLocalUpdate,
  createLocalDefaults,
  mapProviders,
  readLocalSettings,
  readSavedModel,
} from './configView'
import { DEFAULT_TETRA_HOST, DEFAULT_TETRA_MODEL, type ReasoningConfigView } from './types'

const VIEW = {
  enabled: true,
  provider: 'tetra',
  hosted: { anthropic: { model: 'claude-opus-5-5', modelSource: 'env', keySource: null } },
  ollamaHost: 'http://ollama:11434',
  modelId: 'granite3.3:8b',
  tetraHost: 'http://tetra:11435',
  tetraModel: 'qwen3:8b',
} as ReasoningConfigView

describe('configView', () => {
  it('gives a value for each provider of a list', () => {
    expect(mapProviders(['ollama', 'tetra'] as const, (provider) => provider.length)).toEqual({
      ollama: 6,
      tetra: 5,
    })
  })

  it('reads each local runtime under its own name', () => {
    expect(readLocalSettings(VIEW)).toEqual({
      ollama: { host: 'http://ollama:11434', model: 'granite3.3:8b' },
      tetra: { host: 'http://tetra:11435', model: 'qwen3:8b' },
    })
  })

  it("falls back on Tetra's defaults for a server older than #470", () => {
    const old = { ...VIEW, tetraHost: undefined, tetraModel: undefined }
    expect(readLocalSettings(old).tetra).toEqual({
      host: DEFAULT_TETRA_HOST,
      model: DEFAULT_TETRA_MODEL,
    })
    expect(createLocalDefaults().tetra).toEqual(readLocalSettings(old).tetra)
  })

  it('gives a new copy of the defaults each time', () => {
    const first = createLocalDefaults()
    first.tetra.model = 'changed'
    expect(createLocalDefaults().tetra.model).toBe(DEFAULT_TETRA_MODEL)
  })

  it('writes the local runtimes back under their wire names, trimmed', () => {
    const update = buildLocalUpdate({
      ollama: { host: ' http://o ', model: ' m1 ' },
      tetra: { host: 'http://t', model: 'm2 ' },
    })
    expect(update).toEqual({
      ollamaHost: 'http://o',
      modelId: 'm1',
      tetraHost: 'http://t',
      tetraModel: 'm2',
    })
    expect(LOCAL_FIELDS.tetra).toEqual({ host: 'tetraHost', model: 'tetraModel' })
  })

  it('reads the saved model of any provider', () => {
    expect(readSavedModel(VIEW, 'ollama')).toBe('granite3.3:8b')
    expect(readSavedModel(VIEW, 'tetra')).toBe('qwen3:8b')
    expect(readSavedModel(VIEW, 'anthropic')).toBe('claude-opus-5-5')
    expect(readSavedModel(VIEW, 'openai')).toBe('')
  })
})
