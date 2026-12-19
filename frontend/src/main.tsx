import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { purgeLegacyGeminiKeys } from './lib/legacy'
import './index.css'

// Remove any old Gemini key/model that the single-file prototype stored.
purgeLegacyGeminiKeys()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
