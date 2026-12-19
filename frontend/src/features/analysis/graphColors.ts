/**
 * Colour of each graph node kind, read by the Cytoscape canvas, the legend
 * chips and the node details panel so a node keeps one colour everywhere.
 *
 * Element kinds borrow their hue from the OCR element palette in
 * `shared/elementColors.ts`, so a section header is the same orange in the
 * graph as on the page overlay. Kinds with no OCR element counterpart own
 * their colour here.
 */

import { ELEMENT_COLORS } from '@/shared/elementColors'
import type { GraphNode } from './graphApi'

export const GRAPH_NODE_COLORS: Readonly<Record<string, string>> = Object.freeze({
  document: '#1E293B',
  SectionHeader: ELEMENT_COLORS.section_header,
  Paragraph: ELEMENT_COLORS.text,
  TextElement: ELEMENT_COLORS.text,
  Table: ELEMENT_COLORS.table,
  Figure: ELEMENT_COLORS.picture,
  List: ELEMENT_COLORS.list,
  ListItem: ELEMENT_COLORS.list,
  Formula: ELEMENT_COLORS.formula,
  Code: ELEMENT_COLORS.code,
  Caption: ELEMENT_COLORS.caption,
  PageHeader: '#64748B',
  PageFooter: '#64748B',
  KeyValueArea: '#D946EF',
  FormArea: '#D946EF',
  DocumentIndex: '#0EA5E9',
  Page: '#94A3B8',
  Chunk: '#DC2626',
})

/**
 * The inks of the Cytoscape canvas, which cannot read CSS variables. They are
 * literal on purpose: labels sit on the coloured nodes, not on the theme.
 */
export const GRAPH_INK = Object.freeze({
  /** Labels and borders of the nodes. */
  label: '#0F172A',
  /** Labels on the dark document and chunk nodes. */
  labelOnDark: '#F8FAFC',
  edge: '#94A3B8',
  edgeLabel: '#64748B',
  /** The NEXT edges, dashed. */
  edgeNext: '#64748B',
  edgeOnPage: '#CBD5E1',
  /** The box drawn around a section and its content. */
  groupFill: '#F97316',
  groupBorder: '#FDBA74',
  /** The node whose details are open. */
  selected: '#0EA5E9',
  /** A details panel with no node. */
  none: '#64748B',
})

/**
 * Colour of one node. Document, page and chunk nodes are coloured by group
 * because their `label` is not an element kind; an element whose kind has no
 * entry falls back to the plain text colour, like the generic `TextElement`.
 */
export function graphNodeColor(node: Pick<GraphNode, 'group' | 'label'>): string {
  if (node.group === 'document') return GRAPH_NODE_COLORS.document
  if (node.group === 'page') return GRAPH_NODE_COLORS.Page
  if (node.group === 'chunk') return GRAPH_NODE_COLORS.Chunk
  return GRAPH_NODE_COLORS[node.label ?? ''] ?? GRAPH_NODE_COLORS.TextElement
}
