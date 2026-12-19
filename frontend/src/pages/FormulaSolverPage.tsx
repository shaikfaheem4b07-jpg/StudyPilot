import { useMemo, useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import type { FormulaSolveResult } from '../lib/types'

const RESERVED = new Set([
  'sqrt', 'abs', 'sin', 'cos', 'tan', 'log', 'log10', 'exp', 'pi', 'e',
])

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

export function formulaVariables(formula: string): string[] {
  const names: string[] = []
  for (const match of formula.matchAll(/[A-Za-z_][A-Za-z0-9_]*/g)) {
    const name = match[0]
    if (!RESERVED.has(name) && !names.includes(name)) {
      names.push(name)
    }
  }
  return names
}

function formatValue(value: number): string {
  if (Math.abs(value - Math.round(value)) < 1e-9) {
    return String(Math.round(value))
  }
  return value.toPrecision(10).replace(/0+$/, '').replace(/\.$/, '')
}

export function FormulaSolverPage() {
  const [formula, setFormula] = useState('v = s / t')
  const [solveFor, setSolveFor] = useState('v')
  const [values, setValues] = useState<Record<string, string>>({ s: '100', t: '20' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<FormulaSolveResult | null>(null)

  const names = useMemo(() => formulaVariables(formula), [formula])
  const valueNames = names.filter((name) => name !== solveFor.trim())

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    const numbers: Record<string, number> = {}
    for (const name of valueNames) {
      const raw = (values[name] ?? '').trim()
      if (raw === '') {
        continue
      }
      const parsed = Number(raw)
      if (!Number.isFinite(parsed)) {
        setError(`The value for ${name} is not a number.`)
        return
      }
      numbers[name] = parsed
    }
    setBusy(true)
    try {
      const solved = await api.solveFormula({
        formula: formula.trim(),
        solve_for: solveFor.trim() || null,
        values: numbers,
      })
      setResult(solved)
    } catch (err) {
      setResult(null)
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-bold text-ink">Formula solver</h1>
        <p className="mt-1 text-sm text-muted">
          Type a formula such as v = s / t, fill in the values you know, and the solver finds the
          rest. The answer and the steps come from a solver inside this app, not from AI.
        </p>
      </header>

      <form className="card space-y-4" onSubmit={submit} aria-label="Solve a formula">
        <div className="grid gap-3 sm:grid-cols-2">
          <label>
            <span className="label">Formula</span>
            <input
              className="input"
              value={formula}
              maxLength={300}
              onChange={(event) => setFormula(event.target.value)}
              placeholder="v = s / t"
            />
          </label>
          <label>
            <span className="label">Find (optional)</span>
            <input
              className="input"
              value={solveFor}
              maxLength={40}
              onChange={(event) => setSolveFor(event.target.value)}
              placeholder="v"
            />
          </label>
        </div>
        {valueNames.length > 0 && (
          <fieldset>
            <legend className="label">Values you know</legend>
            <div className="grid gap-3 sm:grid-cols-3">
              {valueNames.map((name) => (
                <label key={name}>
                  <span className="text-xs text-muted">{name}</span>
                  <input
                    className="input mt-1"
                    inputMode="decimal"
                    aria-label={`Value for ${name}`}
                    value={values[name] ?? ''}
                    onChange={(event) =>
                      setValues((prev) => ({ ...prev, [name]: event.target.value }))
                    }
                  />
                </label>
              ))}
            </div>
          </fieldset>
        )}
        {error && (
          <p className="alert-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="btn-primary" disabled={busy || !formula.trim()}>
          {busy ? 'Solving...' : 'Solve'}
        </button>
      </form>

      {result && (
        <section className="card space-y-4" aria-label="Formula result">
          {result.kind === 'solve' ? (
            <div>
              <p className="text-xs text-muted">Answer</p>
              <p className="text-2xl font-bold text-ink">
                {result.solve_for} ={' '}
                {result.solutions.length === 0
                  ? 'any number'
                  : result.solutions
                      .map((item) => formatValue(item.value) + (item.approx ? ' (rounded)' : ''))
                      .join(' or ')}
              </p>
              {result.solutions.some((item) => item.exact !== formatValue(item.value)) && (
                <p className="mt-1 text-xs text-muted">
                  Exact: {result.solutions.map((item) => item.exact).join(' or ')}
                </p>
              )}
            </div>
          ) : (
            <div>
              <p className="text-xs text-muted">Result</p>
              <p className="text-2xl font-bold text-ink">
                {result.value !== null ? formatValue(result.value) : ''}
              </p>
              {result.exact && <p className="mt-1 text-xs text-muted">Exact: {result.exact}</p>}
            </div>
          )}
          <ol className="list-decimal space-y-1 pl-5 text-sm text-ink">
            {result.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          <p className="text-xs text-muted">{result.note}</p>
        </section>
      )}
    </div>
  )
}
