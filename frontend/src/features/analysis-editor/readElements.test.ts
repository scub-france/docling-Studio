import { describe, expect, it } from 'vitest'
import type { Page, PageElement } from '../../shared/types'
import { buildReadElements } from './readElements'

function item(type: string, content: string, self_ref?: string, level = 1): PageElement {
  return { type, bbox: [0, 0, 10, 10], content, level, self_ref }
}
function page(page_number: number, elements: PageElement[]): Page {
  return { page_number, width: 100, height: 100, elements }
}

describe('buildReadElements', () => {
  it('lists the items page after page, in their order, read only', () => {
    const elements = buildReadElements([
      page(1, [item('text', 'One', '#/texts/0'), item('text', 'Two', '#/texts/1')]),
      page(2, [item('table', '| a |', '#/tables/0')]),
    ])
    expect(elements.map((element) => element.id)).toEqual(['#/texts/0', '#/texts/1', '#/tables/0'])
    expect(elements[2]).toEqual({
      id: '#/tables/0',
      selfRef: '#/tables/0',
      type: 'table',
      text: '| a |',
      headingLevel: null,
      depth: 0,
      editable: false,
    })
  })

  it('keys an item without a self_ref by its page and index', () => {
    const elements = buildReadElements([
      page(3, [item('text', 'Kept', '#/texts/4'), item('picture', '', ''), item('text', 'Bare')]),
    ])
    expect(elements.map((element) => [element.id, element.selfRef])).toEqual([
      ['#/texts/4', '#/texts/4'],
      ['3:1', '3:1'],
      ['3:2', '3:2'],
    ])
    // No text: the scene shows the type instead.
    expect(elements[1].text).toBeNull()
  })

  it('keeps one element for an item drawn on two pages', () => {
    const elements = buildReadElements([
      page(1, [item('text', 'Runs over', '#/texts/0')]),
      page(2, [item('text', 'Runs over', '#/texts/0'), item('text', 'After', '#/texts/1')]),
    ])
    expect(elements.map((element) => element.id)).toEqual(['#/texts/0', '#/texts/1'])
  })

  it('gives headings no level and sets what follows a heading one step in', () => {
    const elements = buildReadElements([
      page(1, [
        item('text', 'Preamble', '#/texts/9'),
        item('title', 'Guide', '#/texts/0'),
        item('text', 'Body', '#/texts/2'),
        // `level` is the depth in Docling's tree: it says nothing of the heading.
        item('section_header', 'Detail', '#/texts/3', 2),
        item('list_item', 'Point', '#/texts/4', 3),
      ]),
    ])
    expect(elements.map((element) => [element.text, element.headingLevel, element.depth])).toEqual([
      ['Preamble', null, 0],
      ['Guide', null, 0],
      ['Body', null, 1],
      ['Detail', null, 0],
      ['Point', null, 1],
    ])
  })

  it('gives nothing for no pages', () => {
    expect(buildReadElements([])).toEqual([])
  })
})
