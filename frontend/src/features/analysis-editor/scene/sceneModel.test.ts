import { describe, expect, it } from 'vitest'
import type { Page } from '../../../shared/types'
import {
  boxRef,
  groupRowsByPage,
  headingsByPage,
  indexBoxes,
  orderWithBoxes,
  overviewTint,
  refSlug,
  rowTag,
  stationKind,
  textSlug,
} from './sceneModel'
import type { Bbox, SceneElement } from './types'

function element(id: string, type = 'text', headingLevel: number | null = null): SceneElement {
  return { id, selfRef: `#/texts/${id}`, type, text: id, headingLevel, depth: 0, editable: true }
}

function item(ref: string | undefined, bbox: Bbox, type = 'text') {
  return { type, bbox, content: '', level: 0, self_ref: ref }
}

// Page 1: a heading and a paragraph that runs on to page 2, plus an item
// with no self_ref. Page 2: the end of the paragraph and an empty box.
const PAGES: Page[] = [
  {
    page_number: 1,
    width: 100,
    height: 100,
    elements: [
      item('#/texts/h', [10, 10, 90, 20], 'section_header'),
      item('#/texts/a', [10, 30, 90, 90]),
      item(undefined, [10, 92, 90, 98]),
    ],
  },
  {
    page_number: 2,
    width: 100,
    height: 100,
    elements: [item('#/texts/a', [10, 10, 90, 20]), item('#/texts/b', [10, 30, 10, 40])],
  },
]

describe('indexBoxes', () => {
  it('lists the boxes of each element in page order and skips empty ones', () => {
    const boxes = indexBoxes(PAGES)
    expect(boxes.get('#/texts/a')).toEqual([
      { pageIndex: 0, pageNumber: 1, index: 1, bbox: [10, 30, 90, 90] },
      { pageIndex: 1, pageNumber: 2, index: 0, bbox: [10, 10, 90, 20] },
    ])
    expect(boxes.has('#/texts/b')).toBe(false)
  })

  it('keys an item with no self_ref by its page and index', () => {
    expect(boxRef(1, 2, undefined)).toBe('1:2')
    expect(boxRef(1, 2, '#/texts/x')).toBe('#/texts/x')
    expect(indexBoxes(PAGES).get('1:2')?.[0].pageNumber).toBe(1)
  })
})

describe('reading order of the blocks', () => {
  it('keeps the elements that have a box, in the given order', () => {
    const elements = [element('h', 'section_header'), element('g', 'list'), element('a')]
    expect(orderWithBoxes(elements, indexBoxes(PAGES))).toEqual(['h', 'a'])
  })
})

describe('groupRowsByPage', () => {
  it('lists an element on each of its pages and a boxless one after its predecessor', () => {
    const elements = [element('h', 'section_header'), element('a'), element('g', 'list')]
    expect(Object.fromEntries(groupRowsByPage(elements, indexBoxes(PAGES), PAGES))).toEqual({
      1: ['h', 'a'],
      2: ['a', 'g'],
    })
  })

  it('puts a boxless element that opens the document on the first page', () => {
    const elements = [element('g', 'list'), element('h', 'section_header')]
    expect(groupRowsByPage(elements, indexBoxes(PAGES), PAGES).get(1)).toEqual(['g', 'h'])
  })
})

describe('headingsByPage', () => {
  it('lists each heading under the page of its first box', () => {
    const elements = [element('h', 'section_header'), element('a')]
    const headings = headingsByPage(elements, indexBoxes(PAGES))
    expect(headings.get(1)?.map((heading) => heading.id)).toEqual(['h'])
    expect(headings.has(2)).toBe(false)
  })
})

describe('labels', () => {
  it('gives each kind of element its station and its tag', () => {
    expect(stationKind('section_header')).toBe('head')
    expect(stationKind('title')).toBe('head')
    expect(stationKind('table')).toBe('table')
    expect(stationKind('list_item')).toBe('text')
    expect(rowTag(element('h', 'section_header', 2))).toBe('H2')
    expect(rowTag({ type: 'section_header', headingLevel: null })).toBe('H')
    expect(rowTag(element('t', 'title'))).toBe('T')
    expect(rowTag(element('l', 'list_item'))).toBe('•')
    expect(rowTag(element('t', 'table'))).toBe('TAB')
    expect(rowTag(element('p'))).toBe('¶')
  })

  it('turns refs and texts into test hook suffixes', () => {
    expect(refSlug('#/texts/12')).toBe('texts-12')
    expect(textSlug('Editor alpha paragraph marker.')).toBe('editor-alpha-paragraph-marker')
    expect(textSlug(null)).toBe('')
  })

  it('tints headings, tables and running text apart', () => {
    expect(overviewTint('section_header')).toBe('#f97316')
    expect(overviewTint('table')).toBe('#8b5cf6')
    expect(overviewTint('text')).not.toBe(overviewTint('table'))
    expect(overviewTint('unknown')).toBe('#9ca3af')
  })
})
