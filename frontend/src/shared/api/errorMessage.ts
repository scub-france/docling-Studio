/** What a caught error says, for a store to show; `fallback` when it is not an `Error`. */
export function toErrorMessage(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback
}
