export type FlagOverrideScope = 'global' | 'org' | 'user'
export type FlagValueScalar = boolean | number | string
export type FlagValueType = 'boolean' | 'integer' | 'string' | 'float'
export type FlagConfiguredSource = 'user_db' | 'org_db' | 'rule' | 'global_db' | 'env' | 'default'
export type FlagLifecycle = 'permanent' | 'migration' | 'deprecated'

export interface FlagBlastRadius {
  consumerCount: number
  plumbingCount: number
  testCount: number
  consumerFiles: string[]
}

export interface FlagPreconditionView {
  flag: string
  equals: FlagValueScalar
}

export interface FlagOverrideCounts {
  global: number
  org: number
  user: number
}

export interface FlagOverrideRecord {
  scopeType: FlagOverrideScope
  orgId: string
  userId: string
  flagKey: string
  value: FlagValueScalar
  updatedBy: string
  updatedAt: string
}

export interface FlagTargetScope {
  scopeType: FlagOverrideScope
  orgId: string
  userId: string
}

export interface FlagAdminEntry {
  key: string
  valueType: FlagValueType
  defaultValue: FlagValueScalar
  envDefaultValue: FlagValueScalar
  description: string
  legacyEnvVar: string | null
  preconditions: FlagPreconditionView[]
  requiredCapability: string | null
  allowedValues: string[] | null
  minValue: number | null
  maxValue: number | null
  configuredValue: FlagValueScalar
  configuredSource: FlagConfiguredSource
  effectiveValue: FlagValueScalar
  effectiveReason: string
  blockedBy: string | null
  scopeOverrideValue: FlagValueScalar | null
  overrideCounts: FlagOverrideCounts
  lifecycle?: FlagLifecycle
  removeBy?: string | null
  lifecycleNote?: string
  blastRadius?: FlagBlastRadius
}

export interface FeatureFlagAdminView {
  readOnly: boolean
  canEditGlobal: boolean
  allowedOrgId: string | null
  knownOrgs: string[]
  knownUsers: string[]
  capabilities: Record<string, boolean>
  target: FlagTargetScope
  flags: FlagAdminEntry[]
  overrides: FlagOverrideRecord[]
}

export interface FlagAdminQuery {
  scopeType?: FlagOverrideScope
  orgId?: string
  userId?: string
}

export interface FlagOverrideUpsertPayload {
  scopeType: FlagOverrideScope
  orgId?: string
  userId?: string
  flagKey: string
  value: FlagValueScalar
}

export interface FlagOverrideDeleteParams {
  scopeType: FlagOverrideScope
  orgId?: string
  userId?: string
  flagKey?: string
}

export type FlagCategoryId = 'surfaces' | 'pipeline' | 'askMcp' | 'integrations' | 'quotas'
