import { useState } from 'react'
import './auth.css'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const MIN_PASSWORD = 12

function Brand() {
  return (
    <a href="/" className="a-brand" aria-label="Skopli home">
      <span className="a-mark">s</span>
      <span className="a-wordmark"><i>skopli</i><b>.</b></span>
    </a>
  )
}

const post = (path, body) => fetch(`${API}${path}`, {
  method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
}).then(async (r) => {
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(' ') : data.detail || 'Something went wrong. Please try again.')
  return data
})

const friendly = (err) => err.message === 'Failed to fetch' ? 'Cannot reach Skopli right now. Check your connection and try again.' : err.message

function Shell({ children }) {
  return (
    <div className="a-page a-page-single">
      <main className="a-main">
        <div className="a-top"><Brand/></div>
        <div className="a-card">{children}</div>
        <p className="a-bottom"><a href="/login">← Back to sign in</a></p>
      </main>
    </div>
  )
}

function ForgotForm() {
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [sent, setSent] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e) => {
    e.preventDefault()
    setError(''); setBusy(true)
    try { await post('/auth/forgot', { email: email.trim() }); setSent(true) }
    catch (err) { setError(friendly(err)) }
    finally { setBusy(false) }
  }

  if (sent) {
    return (
      <Shell>
        <h1>Check your email</h1>
        <p className="a-sub">If an account exists for <b>{email.trim()}</b>, we’ve sent a link to reset the password. It expires in 30 minutes.</p>
        <div className="a-howto" style={{ marginTop: 24 }}>
          <strong>Nothing arrived?</strong>
          <ol>
            <li>Check your spam or promotions folder.</li>
            <li>Make sure it’s the email you signed up with.</li>
            <li>If you signed up with Google or GitHub, just use that button to sign in.</li>
          </ol>
        </div>
        <p className="a-switch"><button type="button" className="a-linkbtn" onClick={() => setSent(false)}>Try a different email</button></p>
      </Shell>
    )
  }
  return (
    <Shell>
      <h1>Forgot your password?</h1>
      <p className="a-sub">Enter the email you signed up with and we’ll send you a link to choose a new one.</p>
      {error && <div className="a-alert error" role="alert">{error}</div>}
      <form className="a-form" onSubmit={submit}>
        <label className="a-field">
          <span>Email</span>
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" autoFocus disabled={busy} placeholder="you@studio.com"/>
        </label>
        <button type="submit" className="a-submit" disabled={busy}>{busy ? 'Sending…' : 'Send reset link'}{!busy && <span aria-hidden="true">→</span>}</button>
      </form>
    </Shell>
  )
}

function ResetForm({ token }) {
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [visible, setVisible] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  const long = password.length >= MIN_PASSWORD

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (!long) { setError(`Your password must be at least ${MIN_PASSWORD} characters.`); return }
    if (password !== confirm) { setError('The two passwords don’t match.'); return }
    setBusy(true)
    try {
      await post('/auth/reset', { token, password })
      setDone(true)
      setTimeout(() => window.location.assign('/app'), 1400)
    } catch (err) { setError(friendly(err)) }
    finally { setBusy(false) }
  }

  if (!token) {
    return (
      <Shell>
        <h1>This link isn’t complete</h1>
        <p className="a-sub">Open the link from the email exactly as it was sent, or ask for a new one.</p>
        <a className="a-submit" href="/forgot-password" style={{ marginTop: 24, textDecoration: 'none' }}>Get a new link</a>
      </Shell>
    )
  }
  return (
    <Shell>
      <h1>{done ? 'Password changed' : 'Choose a new password'}</h1>
      <p className="a-sub">{done ? 'You’re signed in. Taking you to Skopli…' : 'You’ll be signed out everywhere else, for safety.'}</p>
      {error && <div className="a-alert error" role="alert">{error}{error.includes('expired') && <> <a href="/forgot-password">Get a new link</a></>}</div>}
      {done && <div className="a-alert ok" role="status">✓ Your new password is saved.</div>}
      {!done && (
        <form className="a-form" onSubmit={submit}>
          <label className="a-field">
            <span>New password</span>
            <div className="a-password">
              <input type={visible ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="new-password" autoFocus disabled={busy} placeholder={`At least ${MIN_PASSWORD} characters`}/>
              <button type="button" onClick={() => setVisible((v) => !v)} aria-label={visible ? 'Hide password' : 'Show password'}>{visible ? 'Hide' : 'Show'}</button>
            </div>
            <span className={`a-hint ${password ? (long ? 'ok' : 'short') : ''}`}>{long ? '✓ Long enough' : password ? `${MIN_PASSWORD - password.length} more characters` : 'A short sentence works well.'}</span>
          </label>
          <label className="a-field">
            <span>Type it again</span>
            <input type={visible ? 'text' : 'password'} value={confirm} onChange={(e) => setConfirm(e.target.value)} required autoComplete="new-password" disabled={busy}/>
            {confirm && <span className={`a-hint ${confirm === password ? 'ok' : 'short'}`}>{confirm === password ? '✓ Matches' : 'Doesn’t match yet'}</span>}
          </label>
          <button type="submit" className="a-submit" disabled={busy}>{busy ? 'Saving…' : 'Save new password'}{!busy && <span aria-hidden="true">→</span>}</button>
        </form>
      )}
    </Shell>
  )
}

export default function PasswordReset({ mode }) {
  if (mode === 'forgot') return <ForgotForm/>
  // Our links use ?token=…; Supabase's reset links put the session in the #fragment.
  const query = new URLSearchParams(window.location.search).get('token')
  const fragment = new URLSearchParams(window.location.hash.slice(1)).get('access_token')
  return <ResetForm token={query || fragment || ''}/>
}
