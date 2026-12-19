/**
 * The old single-file prototype stored a Gemini API key and model in
 * localStorage. Phase 3 removes all browser-side key storage: these keys are
 * purged on app start and are never read or sent anywhere.
 */
export const LEGACY_KEYS = ['studypilot_gemini_key', 'studypilot_gemini_model'] as const

export function purgeLegacyGeminiKeys(storage: Storage = window.localStorage): string[] {
  const removed: string[] = []
  for (const key of LEGACY_KEYS) {
    try {
      if (storage.getItem(key) !== null) {
        storage.removeItem(key)
        removed.push(key)
      }
    } catch {
      // Storage can be blocked (private mode, disabled cookies). Nothing to do.
    }
  }
  return removed
}
