export type AuthMode = 'disabled' | 'fake-oidc' | 'oidc'

export interface PrincipalView {
  userId: string
  orgId: string
  roles: string[]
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
