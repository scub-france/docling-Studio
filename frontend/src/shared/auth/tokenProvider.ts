export type AccessTokenGetter = () => string | null | Promise<string | null>

let registeredGetter: AccessTokenGetter | null = null

export function registerAccessTokenProvider(getter: AccessTokenGetter | null): void {
  registeredGetter = getter
}

export async function resolveAccessToken(): Promise<string | null> {
  if (!registeredGetter) return null
  const token = await registeredGetter()
  if (!token || token.trim().length === 0) return null
  return token
}
