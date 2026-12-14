import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import { CapabilityProvider } from './CapabilityProvider'
import { ThemeProvider } from './ThemeProvider'
import { installFetchMock } from '../test/fixtures'

function renderApp(path = '/workouts'): void {
  render(<MemoryRouter initialEntries={[path]}><ThemeProvider><CapabilityProvider><App /></CapabilityProvider></ThemeProvider></MemoryRouter>)
}

describe('application shell', () => {
  beforeEach(() => { installFetchMock() })
  afterEach(() => { vi.unstubAllGlobals(); window.localStorage.clear() })

  it('renders the factual logger and simplified primary destinations', async () => {
    renderApp()
    expect(await screen.findByRole('heading', { name: 'Workout Log' })).toBeInTheDocument()
    const labels = ["Today's Training", 'Calendar', 'Data Sources', 'Workout Log', 'Settings']
    for (const label of labels) expect(screen.getAllByRole('link', { name: label }).length).toBeGreaterThan(0)
    expect(screen.queryByRole('link', { name: 'Training Reports' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Training Plan' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Progress' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Training Notes' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Load & Readiness' })).not.toBeInTheDocument()
  })

  it("uses Today's Training as the home page and keeps the retired Quick Log URL working", async () => {
    renderApp('/quick-log')
    expect(await screen.findByRole('heading', { name: "Today's Training" })).toBeInTheDocument()
    expect(screen.getByText(/No run yet today/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Log workout/i })).not.toBeInTheDocument()
  })

  it('navigates to the workout logger without a page reload', async () => {
    const user = userEvent.setup()
    renderApp()
    await screen.findByRole('heading', { name: 'Workout Log' })
    await user.click(screen.getByRole('link', { name: 'Workout Log' }))
    expect(await screen.findByRole('heading', { name: 'Workout Log' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add run without watch' })).toBeInTheDocument()
  })

  it.each(['/reports', '/plans', '/review-plan'])('sends the retired %s route to Today', async (path) => {
    renderApp(path)
    expect(await screen.findByRole('heading', { name: "Today's Training" })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Export for ChatGPT' })).toBeInTheDocument()
  })
})
