import { ref, watch, type Ref } from 'vue'

import type { StorageKey } from '../storage/keys'

/**
 * An on/off switch that keeps its state across visits: 'on' or 'off' in
 * localStorage, its default until it is first changed.
 */
export function useStoredSwitch(key: StorageKey, fallback: boolean): Ref<boolean> {
  const on = ref(readStoredSwitch(key, fallback))
  // Sync: the state is stored as soon as it changes, not at the next tick.
  watch(on, (value) => writeStoredSwitch(key, value), { flush: 'sync' })
  return on
}

export function readStoredSwitch(key: StorageKey, fallback: boolean): boolean {
  try {
    const stored = localStorage.getItem(key)
    return stored === null ? fallback : stored === 'on'
  } catch {
    return fallback
  }
}

export function writeStoredSwitch(key: StorageKey, on: boolean): void {
  try {
    localStorage.setItem(key, on ? 'on' : 'off')
  } catch {
    // Storage can be unavailable (private mode): the switch still works for this visit.
  }
}
