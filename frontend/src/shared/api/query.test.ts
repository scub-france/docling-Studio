import { describe, expect, it } from 'vitest'
import { analysisIdQuery } from './query'

describe('analysisIdQuery', () => {
  it('is empty without an analysis so the backend uses the latest one', () => {
    expect(analysisIdQuery()).toBe('')
    expect(analysisIdQuery('')).toBe('')
  })

  it('scopes the request to the given analysis', () => {
    expect(analysisIdQuery('a1')).toBe('?analysisId=a1')
  })

  it('encodes the id', () => {
    expect(analysisIdQuery('a 1/&b')).toBe('?analysisId=a%201%2F%26b')
  })
})
