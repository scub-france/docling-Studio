import { ROUTES } from './names'

/**
 * Chat gating (#483). Chat is hidden unless the backend shows it
 * (`CHAT_MODE=visible`) and can run a turn: while it is not, its routes lead
 * to the documents instead of a page whose every call would be refused.
 *
 * Pure helper for the router's `beforeEach` guard: the route name to go to
 * instead, or `null` when the requested route stands.
 */
export function resolveChat(routeName: string, chatEnabled: boolean): string | null {
  return routeName === ROUTES.CHAT && !chatEnabled ? ROUTES.DOCS_LIBRARY : null
}
