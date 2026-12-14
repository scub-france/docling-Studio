import { describe, expect, it } from 'vitest'
import {
  buildLocalUpdate,
  createLocalDefaults,
  localField,
  mapProviders,
  readLocalSettings,
  readSavedModel,
} from './configView'
import type { AskModelConfigView } from './types'

const VIEW = {
  enabled: true,
  provider: 'tetra',
  hosted: {
    anthropic: { model: 'claude-opus-5-5', modelSource: 'env', keySource: null },
    openai: { model: '', modelSource: 'env', keySource: null },
  },
  ollamaHost: 'http://ollama:11434',
  ollamaModel: 'granite3.3:8b',
  tetraHost: 'http://tetra:11435',
  tetraModel: 'qwen3:8b',
} as unknown as AskModelConfigView

describe('configView', () => {
  it('gives a value for each provider of a list', () => {
    expect(mapProviders(['ollama', 'tetra'] as const, (provider) => provider.length)).toEqual({
      ollama: 6,
      tetra: 5,
    })
  })

  it('names the wire fields of a local runtime after it', () => {
    expect(localField('ollama', 'Model')).toBe('ollamaModel')
    expect(localField('tetra', 'Host')).toBe('tetraHost')
  })

  it('reads each local runtime under its own name', () => {
    expect(readLocalSettings(VIEW)).toEqual({
      ollama: { host: 'http://ollama:11434', model: 'granite3.3:8b' },
      tetra: { host: 'http://tetra:11435', model: 'qwen3:8b' },
    })
  })

  it('gives a new empty form each time', () => {
    const first = createLocalDefaults()
    first.tetra.model = 'changed'
    expect(createLocalDefaults().tetra).toEqual({ host: '', model: '' })
  })

  it('writes the local runtimes back under their wire names, trimmed', () => {
    const update = buildLocalUpdate({
      ollama: { host: ' http://o ', model: ' m1 ' },
      tetra: { host: 'http://t', model: 'm2 ' },
    })
    expect(update).toEqual({
      ollamaHost: 'http://o',
      ollamaModel: 'm1',
      tetraHost: 'http://t',
      tetraModel: 'm2',
    })
  })

  it('reads the saved model of any provider', () => {
    expect(readSavedModel(VIEW, 'ollama')).toBe('granite3.3:8b')
    expect(readSavedModel(VIEW, 'tetra')).toBe('qwen3:8b')
    expect(readSavedModel(VIEW, 'anthropic')).toBe('claude-opus-5-5')
    expect(readSavedModel(VIEW, 'openai')).toBe('')
  })
})
