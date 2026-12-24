export { useAuthStore, DEV_TOKEN_STORAGE_KEY, RETURN_TO_STORAGE_KEY } from './store'
export { default as AuthStatusControl } from './ui/AuthStatusControl.vue'
export {
  createOidcClient,
  resolveAuthorityUrl,
  buildOidcSettings,
  type OidcClient,
} from './oidcClient'
export type {
  AuthConfigResponse,
  AuthMode,
  DevPersona,
  Permission,
  PrincipalView,
} from '@/shared/auth'
