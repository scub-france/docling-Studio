export {
  useAuthStore,
  DEV_TOKEN_STORAGE_KEY,
  DEV_PERSONA_STORAGE_KEY,
  RETURN_TO_STORAGE_KEY,
  type LoginOptions,
} from './store'
export { default as AuthStatusControl } from './ui/AuthStatusControl.vue'
export {
  createOidcClient,
  resolveAuthorityUrl,
  buildOidcSettings,
  type OidcClient,
} from './oidcClient'
export type { DevPersonaTokenResponse } from './api'
export type {
  AuthConfigResponse,
  AuthMode,
  DevPersona,
  Permission,
  PrincipalView,
} from '@/shared/auth'
