// @vitest-environment jsdom
import { describe, expect, it, vi } from 'vitest'

import { takeFiles, useFilePicker } from './useFilePicker'

function changeEvent(files: File[]): { event: Event; input: HTMLInputElement } {
  const input = document.createElement('input')
  input.type = 'file'
  Object.defineProperty(input, 'files', { value: files, configurable: true })
  const event = new Event('change')
  Object.defineProperty(event, 'target', { value: input })
  return { event, input }
}

describe('useFilePicker', () => {
  it('opens the bound input', () => {
    const picker = useFilePicker()
    picker.input.value = document.createElement('input')
    const click = vi.spyOn(picker.input.value, 'click').mockImplementation(() => {})

    picker.open()

    expect(click).toHaveBeenCalledOnce()
  })

  it('does nothing before the input is mounted', () => {
    expect(() => useFilePicker().open()).not.toThrow()
  })
})

describe('takeFiles', () => {
  it('returns the picked files and empties the input, so the same file can be picked again', () => {
    const file = new File(['%PDF'], 'a.pdf')
    const { event, input } = changeEvent([file])
    const value = vi.spyOn(input, 'value', 'set')

    expect(takeFiles(event)).toEqual([file])
    expect(value).toHaveBeenCalledWith('')
  })

  it('returns nothing when the picker was closed', () => {
    const { event } = changeEvent(null as unknown as File[])
    expect(takeFiles(event)).toEqual([])
  })
})
