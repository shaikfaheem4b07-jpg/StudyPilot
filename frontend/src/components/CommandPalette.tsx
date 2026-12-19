import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTheme, type ThemeChoice } from '../theme/ThemeProvider'

interface Command {
  id: string
  label: string
  hint: string
  keywords: string
  run: () => void
}

const PAGES: Array<[path: string, name: string, hint: string, keywords: string]> = [
  ['/', 'Dashboard', 'Overview', 'home summary mastery'],
  ['/chat', 'Chat', 'Ask your documents', 'ask assistant citations'],
  ['/documents', 'Documents', 'Upload and manage PDFs', 'upload pdf files'],
  ['/subjects', 'Subjects', 'Group your material', 'topics folders'],
  ['/quizzes', 'Quizzes', 'Practice and scores', 'test practice attempt'],
  ['/flashcards', 'Flashcards', 'Reviews and decks', 'sm2 cards review due'],
  ['/exam-predictor', 'Exam predictor', 'Topic hints from past papers', 'past papers topics predict exam'],
  ['/mind-maps', 'Mind maps', 'Graph notes from a document', 'graph nodes branches map'],
  ['/formula-solver', 'Formula solver', 'Solve maths with steps', 'maths equation solve physics formula'],
  ['/ai-providers', 'AI providers', 'Keys and models', 'api key gemini settings'],
]

const THEMES: Array<[choice: ThemeChoice, label: string, keywords: string]> = [
  ['light', 'Use light theme', 'light day'],
  ['dark', 'Use dark theme', 'dark night'],
  ['system', 'Follow the system theme', 'system auto'],
]

interface CommandPaletteProps {
  open: boolean
  onClose: () => void
}

export function CommandPalette({ open, onClose }: CommandPaletteProps) {
  const navigate = useNavigate()
  const { setChoice } = useTheme()
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const listId = useId()

  const commands: Command[] = [
    ...PAGES.map(([path, name, hint, keywords]) => ({
      id: path,
      label: `Go to ${name}`,
      hint,
      keywords,
      run: () => {
        navigate(path)
        onClose()
      },
    })),
    ...THEMES.map(([choice, label, keywords]) => ({
      id: `theme-${choice}`,
      label,
      hint: 'Appearance',
      keywords: `appearance ${keywords}`,
      run: () => {
        setChoice(choice)
        onClose()
      },
    })),
  ]

  const needle = query.trim().toLowerCase()
  const filtered = needle
    ? commands.filter((command) =>
        `${command.label} ${command.hint} ${command.keywords}`.toLowerCase().includes(needle),
      )
    : commands

  useEffect(() => {
    if (!open) {
      return
    }
    setQuery('')
    setActive(0)
    inputRef.current?.focus()
  }, [open])

  if (!open) {
    return null
  }

  function move(step: number) {
    setActive((index) => (filtered.length === 0 ? 0 : (index + step + filtered.length) % filtered.length))
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      onClose()
    } else if (event.key === 'ArrowDown') {
      event.preventDefault()
      move(1)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      move(-1)
    } else if (event.key === 'Enter') {
      event.preventDefault()
      filtered[active]?.run()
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
            onChange={(event) => {
              setQuery(event.target.value)
              setActive(0)
            }}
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
                onClick={() => command.run()}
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
