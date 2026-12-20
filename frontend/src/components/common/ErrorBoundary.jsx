import { Component } from 'react'

export default class ErrorBoundary extends Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children

    return (
      <main className="grid min-h-dvh place-content-center justify-items-center gap-6 p-6 text-center">
        <h1 className="text-2xl font-semibold">FinTrack AI couldn’t load this page</h1>
        <a href="/" className="button primary">Reload home</a>
      </main>
    )
  }
}
