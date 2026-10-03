import { useEffect, useState } from 'react'
import './auth.css'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

const call = (path, options = {}) => fetch(`${API}${path}`, {
  credentials: 'include',
  ...options,
  headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
}).then(async (r) => {
  const data = await r.json().catch(() => ({}))
  if (!r.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong. Please try again.')
    error.status = r.status
    throw error
  }
  return data
})

function Brand() {
  return (
    <a href="/" className="a-brand" aria-label="Skopli home">
      <span className="a-mark">s</span>
      <span className="a-wordmark"><i>skopli</i><b>.</b></span>
    </a>
  )
}

// Second step of sign-up: connect the inbox Skopli should check (usually the sign-in email).
export default function Welcome() {
  const [user, setUser] = useState(null)
  const [address, setAddress] = useState('')
  const [password, setPassword] = useState('')
  const [server, setServer] = useState('imap.gmail.com')
  const [visible, setVisible] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)

  useEffect(() => {
    call('/auth/me').then((me) => {
      setUser(me)
      return call('/email/status').then((status) => {
        if (status.configured) window.location.replace('/app')
        setAddress(status.suggested_address || me.email || '')
      })
    }).catch((e) => {
      if (e.status === 401) window.location.replace('/login')
      else setError(e.message === 'Failed to fetch' ? 'Cannot reach Skopli right now. Check your connection and try again.' : e.message)
    })
  }, [])

  const connect = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await call('/email/connect', { method: 'POST', body: JSON.stringify({ email_address: address, app_password: password, imap_server: server }) })
      setDone(true)
      setTimeout(() => window.location.assign('/app#clients'), 1200)
    } catch (err) {
      setError(err.message === 'Failed to fetch' ? 'Cannot reach Skopli right now. Check your connection and try again.' : err.message)
    } finally {
      setBusy(false)
    }
  }

  const firstName = (user?.name || '').split(' ')[0]

  return (
    <div className="a-page">
      <aside className="a-side">
        <Brand/>
        <div className="a-side-body">
          <p className="a-quote">Skopli only reads <em>client email.</em></p>
          <ul className="a-points a-points-static">
            <li>Opens your inbox to find email from the clients you add</li>
            <li>Newsletters and everyone else stay untouched and unread</li>
            <li>Saves replies to your Drafts. It never sends anything</li>
            <li>Your app password is stored encrypted. Revoke it any time</li>
          </ul>
        </div>
      </aside>

      <main className="a-main">
        <div className="a-top"><span className="a-mobile-brand"><Brand/></span></div>

        <div className="a-card">
          <ol className="a-steps" aria-label="Sign-up progress">
            <li className="done">Account created</li>
            <li className="active">Connect your inbox</li>
            <li>Add a client</li>
          </ol>

          <h1>{done ? 'Inbox connected' : `Connect your inbox${firstName ? `, ${firstName}` : ''}`}</h1>
          <p className="a-sub">{done ? 'Taking you to your clients…' : 'This is the inbox where your clients email you. Skopli checks it for requests outside what you agreed.'}</p>

          {error && <div className="a-alert error" role="alert">{error}</div>}
          {done && <div className="a-alert ok" role="status">✓ {address} is connected.</div>}

          {!done && (
            <form className="a-form" onSubmit={connect}>
              <label className="a-field">
                <span>Email address</span>
                <input type="email" value={address} onChange={(e) => setAddress(e.target.value)} required autoComplete="email" disabled={busy}/>
              </label>

              <label className="a-field">
                <span>Gmail app password</span>
                <div className="a-password">
                  <input type={visible ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="off" disabled={busy} placeholder="xxxx xxxx xxxx xxxx"/>
                  <button type="button" onClick={() => setVisible((v) => !v)} aria-label={visible ? 'Hide password' : 'Show password'}>{visible ? 'Hide' : 'Show'}</button>
                </div>
                <span className="a-hint">Not your normal Gmail password: a 16-character code made for Skopli.</span>
              </label>

              <div className="a-howto">
                <strong>Get an app password in a minute</strong>
                <ol>
                  <li>Make sure 2-Step Verification is on for your Google account.</li>
                  <li>Open <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">myaccount.google.com/apppasswords</a>.</li>
                  <li>Type “Skopli”, click <b>Create</b>, and paste the 16 characters above.</li>
                </ol>
              </div>

              <details className="a-more">
                <summary>Not using Gmail?</summary>
                <label className="a-field">
                  <span>IMAP server</span>
                  <input value={server} onChange={(e) => setServer(e.target.value)} placeholder="imap.gmail.com" disabled={busy}/>
                </label>
              </details>

              <button type="submit" className="a-submit" disabled={busy}>
                {busy ? 'Checking your inbox…' : 'Connect inbox'}{!busy && <span aria-hidden="true">→</span>}
              </button>
            </form>
          )}

          {!done && <p className="a-switch"><a href="/app">Skip for now</a>. You can connect it later in Settings.</p>}
        </div>
      </main>
    </div>
  )
}
