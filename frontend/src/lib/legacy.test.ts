import { describe, expect, it } from 'vitest'
import { LEGACY_KEYS, purgeLegacyGeminiKeys } from './legacy'

describe('purgeLegacyGeminiKeys', () => {
  it('removes the old Gemini key and model from storage', () => {
    localStorage.setItem('studypilot_gemini_key', 'AIzaSy-old-secret')
    localStorage.setItem('studypilot_gemini_model', 'gemini-2.5-flash')
    localStorage.setItem('studypilot_theme', 'dark')

    const removed = purgeLegacyGeminiKeys(localStorage)

    expect(removed.sort()).toEqual([...LEGACY_KEYS].sort())
    expect(localStorage.getItem('studypilot_gemini_key')).toBeNull()
    expect(localStorage.getItem('studypilot_gemini_model')).toBeNull()
    expect(localStorage.getItem('studypilot_theme')).toBe('dark')
  })

  it('is a no-op when no legacy key exists', () => {
    expect(purgeLegacyGeminiKeys(localStorage)).toEqual([])
  })
})
