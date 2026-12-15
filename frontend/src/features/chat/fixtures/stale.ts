/**
 * A citation gone stale, for the tests of Chat: the golden files the backend
 * asserts for it (`document-parser/tests/fixtures/chat_recheck/`,
 * `test_chat_recheck_golden.py`). A turn cited the manual, then the manual
 * was edited in the editor. For each scenario (`changed`, `moved`):
 *
 * - `stale`: the turn as its conversation then returns it;
 * - `recheck`: what `POST …/turns/{id}/recheck` answers;
 * - `rechecked`: the turn as its conversation returns it after.
 */
import type { ChatTurn, TurnRecheck } from '../types'

export interface StaleScenario {
  stale: ChatTurn
  recheck: TurnRecheck
  rechecked: ChatTurn
}

const files = import.meta.glob<unknown>(
  '../../../../../document-parser/tests/fixtures/chat_recheck/*.json',
  { import: 'default', eager: true },
)

function fileOf<T>(scenario: string, part: keyof StaleScenario): T {
  const path = Object.keys(files).find((name) => name.endsWith(`/${scenario}.${part}.json`))
  if (!path) throw new Error(`No golden file ${scenario}.${part}.json`)
  // Each test gets its own copy: a store may write in what it is given.
  return JSON.parse(JSON.stringify(files[path])) as T
}

/** The three golden files of a scenario. */
export function staleOf(scenario: 'changed' | 'moved'): StaleScenario {
  return {
    stale: fileOf<ChatTurn>(scenario, 'stale'),
    recheck: fileOf<TurnRecheck>(scenario, 'recheck'),
    rechecked: fileOf<ChatTurn>(scenario, 'rechecked'),
  }
}
