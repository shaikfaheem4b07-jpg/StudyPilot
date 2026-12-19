import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTheme, type ThemeChoice } from '../theme/ThemeProvider'

interface Command {
  id: string
  label: string
  hint: string
  keywords: string
  run: () => void
}

interface CommandPaletteProps {
  open: boolean
  onClose: () => void
}

export function CommandPalette({ open, onClose }: CommandPaletteProps) {
  const navigate = useNavigate()
  const { setChoice, toggle } = useTheme()
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const listId = useId()

  const commands = useMemo<Command[]>(() => {
    const go = (path: string) => () => {
      navigate(path)
      onClose()
    }
    const theme = (choice: ThemeChoice) => () => {
      setChoice(choice)
      onClose()
    }
    return [
      { id: 'dashboard', label: 'Go to Dashboard', hint: 'Overview', keywords: 'home summary mastery', run: go('/') },
      { id: 'chat', label: 'Go to Chat', hint: 'Ask your documents', keywords: 'ask assistant citations', run: go('/chat') },
      { id: 'documents', label: 'Go to Documents', hint: 'Upload and manage PDFs', keywords: 'upload pdf files', run: go('/documents') },
      { id: 'subjects', label: 'Go to Subjects', hint: 'Group your material', keywords: 'topics folders', run: go('/subjects') },
      { id: 'quizzes', label: 'Go to Quizzes', hint: 'Practice and scores', keywords: 'test practice attempt', run: go('/quizzes') },
      { id: 'flashcards', label: 'Go to Flashcards', hint: 'Reviews and decks', keywords: 'sm2 cards review due', run: go('/flashcards') },
      { id: 'providers', label: 'Go to AI providers', hint: 'Keys and models', keywords: 'api key gemini settings', run: go('/ai-providers') },
      { id: 'theme-toggle', label: 'Toggle light or dark theme', hint: 'Appearance', keywords: 'dark light mode appearance', run: () => { toggle(); onClose() } },
      { id: 'theme-light', label: 'Use light theme', hint: 'Appearance', keywords: 'light day appearance', run: theme('light') },
      { id: 'theme-dark', label: 'Use dark theme', hint: 'Appearance', keywords: 'dark night appearance', run: theme('dark') },
      { id: 'theme-system', label: 'Follow the system theme', hint: 'Appearance', keywords: 'system auto appearance', run: theme('system') },
    ]
  }, [navigate, onClose, setChoice, toggle])

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase()
    if (!needle) {
      return commands
    }
    return commands.filter((command) =>
      `${command.label} ${command.hint} ${command.keywords}`.toLowerCase().includes(needle),
    )
  }, [commands, query])

  useEffect(() => {
    if (!open) {
      return
    }
    setQuery('')
    setActive(0)
    const timer = window.setTimeout(() => inputRef.current?.focus(), 0)
    return () => window.clearTimeout(timer)
  }, [open])

  useEffect(() => {
    setActive(0)
  }, [query])

  if (!open) {
    return null
  }

  function runCommand(command: Command | undefined) {
    if (!command) {
      return
    }
    command.run()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault()
      onClose()
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActive((index) => (filtered.length === 0 ? 0 : (index + 1) % filtered.length))
      return
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActive((index) => (filtered.length === 0 ? 0 : (index - 1 + filtered.length) % filtered.length))
      return
    }
    if (event.key === 'Enter') {
      event.preventDefault()
      runCommand(filtered[active])
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 px-4 pt-[12vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose()
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-line bg-card shadow-2xl"
        onKeyDown={handleKeyDown}
      >
        <div className="flex items-center gap-2 border-b border-line px-4 py-3">
          <label className="sr-only" htmlFor="command-input">
            Search commands
          </label>
          <input
            id="command-input"
            ref={inputRef}
            className="w-full bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none"
            placeholder="Search pages, settings and themes..."
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-autocomplete="list"
          />
          <span className="kbd">Esc</span>
        </div>
        <ul id={listId} role="listbox" aria-label="Commands" className="max-h-80 overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <li className="px-3 py-6 text-center text-sm text-muted">No commands match that search.</li>
          ) : (
            filtered.map((command, index) => (
              <li
                key={command.id}
                role="option"
                aria-selected={index === active}
                className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2 text-sm ${
                  index === active ? 'bg-primary/15 text-ink' : 'text-muted hover:bg-hover'
                }`}
                onMouseEnter={() => setActive(index)}
                onClick={() => runCommand(command)}
              >
                <span className="font-medium">{command.label}</span>
                <span className="text-xs text-muted">{command.hint}</span>
              </li>
            ))
          )}
        </ul>
        <div className="flex items-center gap-3 border-t border-line px-4 py-2 text-xs text-muted">
          <span>
            <span className="kbd">↑</span> <span className="kbd">↓</span> to move
          </span>
          <span>
            <span className="kbd">Enter</span> to choose
          </span>
        </div>
      </div>
    </div>
  )
}
