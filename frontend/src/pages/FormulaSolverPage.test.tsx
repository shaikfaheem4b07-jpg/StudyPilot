import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../lib/api'
import type { FormulaSolveResult } from '../lib/types'
import { FormulaSolverPage, formulaVariables } from './FormulaSolverPage'

const RESULT: FormulaSolveResult = {
  formula: 'v = s / t',
  solve_for: 'v',
  kind: 'solve',
  value: null,
  exact: null,
  solutions: [{ value: 5, exact: '5', approx: false }],
  steps: [
    'Write the formula: v = s / t',
    'Put in the known values: s = 100, t = 20.',
    'Answer: v = 5.',
  ],
  note: 'The answer and every step come from a deterministic solver in this app. No AI provider is used.',
}

beforeEach(() => {
  vi.spyOn(api, 'solveFormula').mockResolvedValue(RESULT)
})

describe('formulaVariables', () => {
  it('lists names once and skips functions and constants', () => {
    expect(formulaVariables('v = s / t')).toEqual(['v', 's', 't'])
    expect(formulaVariables('2 * pi * r + sqrt(area)')).toEqual(['r', 'area'])
  })
})

describe('FormulaSolverPage', () => {
  it('sends the formula, target and values, then shows the steps', async () => {
    const user = userEvent.setup()
    render(<FormulaSolverPage />)

    expect(screen.getByLabelText('Value for s')).toHaveValue('100')
    expect(screen.queryByLabelText('Value for v')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Solve' }))

    expect(api.solveFormula).toHaveBeenCalledWith({
      formula: 'v = s / t',
      solve_for: 'v',
      values: { s: 100, t: 20 },
    })
    const answer = await screen.findByRole('region', { name: 'Formula result' })
    expect(answer).toHaveTextContent('v = 5')
    expect(answer).toHaveTextContent('Put in the known values: s = 100, t = 20.')
    expect(answer).toHaveTextContent('No AI provider is used')
  })

  it('stops on a value that is not a number', async () => {
    const user = userEvent.setup()
    render(<FormulaSolverPage />)

    const t = screen.getByLabelText('Value for t')
    await user.clear(t)
    await user.type(t, 'twenty')
    await user.click(screen.getByRole('button', { name: 'Solve' }))

    expect(screen.getByRole('alert')).toHaveTextContent('The value for t is not a number.')
    expect(api.solveFormula).not.toHaveBeenCalled()
  })

  it('shows the server error', async () => {
    vi.spyOn(api, 'solveFormula').mockRejectedValue(
      new ApiError(422, 'missing_value', "Give a value for 't'."),
    )
    const user = userEvent.setup()
    render(<FormulaSolverPage />)

    await user.click(screen.getByRole('button', { name: 'Solve' }))

    expect(await screen.findByRole('alert')).toHaveTextContent("Give a value for 't'. (missing_value)")
  })
})
