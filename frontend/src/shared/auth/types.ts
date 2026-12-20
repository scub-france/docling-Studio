export type AuthMode = 'disabled' | 'fake-oidc' | 'oidc'

export type Permission =
  | 'document:read'
  | 'document:write'
  | 'document:delete'
  | 'store:read'
  | 'store:write'
  | 'store:manage'
  | 'settings:read'
  | 'settings:manage'
  | 'mcp:read'
  | 'org:manage'
  | 'platform:manage'

export interface PrincipalView {
  userId: string
  orgId: string
  roles: string[]
  permissions?: string[]
  email?: string | null
  displayName?: string | null
  issuer?: string | null
}

export interface DevPersona {
  id: string
  email: string
  displayName: string
  orgId: string
  orgName: string
  roles: string[]
}

export interface AuthConfigResponse {
  mode: AuthMode
  issuerUrl?: string | null
  clientId?: string | null
  scopes?: string[]
  personas?: DevPersona[]
}
