import { useEffect, useState } from 'react'
import './auth.css'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const MIN_PASSWORD = 12

const errorText = (detail) => Array.isArray(detail)
  ? detail.map((issue) => issue.msg).join(' ')
  : typeof detail === 'object' && detail ? JSON.stringify(detail) : detail

function Brand() {
  return (
    <a href="/" className="a-brand" aria-label="Skopli home">
      <span className="a-mark">s</span>
      <span className="a-wordmark"><i>skopli</i><b>.</b></span>
    </a>
  )
}

const GoogleLogo = () => (
  <svg viewBox="0 0 48 48" aria-hidden="true"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"/><path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>
)
const GitHubLogo = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 .5A11.5 11.5 0 0 0 .5 12a11.5 11.5 0 0 0 7.9 10.9c.6.1.8-.3.8-.6v-2c-3.2.7-3.9-1.5-3.9-1.5-.5-1.3-1.3-1.7-1.3-1.7-1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1 1.8 2.8 1.3 3.5 1 .1-.8.4-1.3.7-1.6-2.6-.3-5.3-1.3-5.3-5.7 0-1.3.5-2.3 1.2-3.1-.1-.3-.5-1.5.1-3.1 0 0 1-.3 3.2 1.2a11 11 0 0 1 5.8 0c2.2-1.5 3.2-1.2 3.2-1.2.6 1.6.2 2.8.1 3.1.8.8 1.2 1.9 1.2 3.1 0 4.4-2.7 5.4-5.3 5.7.4.4.8 1.1.8 2.2v3.3c0 .3.2.7.8.6A11.5 11.5 0 0 0 23.5 12 11.5 11.5 0 0 0 12 .5z"/></svg>
)

// "Continue with Google / GitHub": a plain link to the backend, which runs the OAuth flow and returns to /app.
function SocialButtons({ providers, disabled }) {
  return (
    <div className="a-social">
      {[['google', 'Google', <GoogleLogo key="g"/>], ['github', 'GitHub', <GitHubLogo key="h"/>]].map(([id, label, logo]) => {
        const ready = providers?.[id]
        return ready && !disabled
          ? <a key={id} className="a-social-btn" href={`${API}/auth/oauth/${id}/start`}>{logo}Continue with {label}</a>
          : <button key={id} type="button" className="a-social-btn" disabled title={providers ? `${label} sign-in isn't set up yet` : 'Checking…'}>{logo}Continue with {label}</button>
      })}
    </div>
  )
}

function PasswordField({ value, onChange, autoComplete, disabled, showHint }) {
  const [visible, setVisible] = useState(false)
  const long = value.length >= MIN_PASSWORD
  return (
    <label className="a-field">
      <span className="a-label-row">Password{!showHint && <a href="/forgot-password" className="a-forgot">Forgot password?</a>}</span>
      <div className="a-password">
        <input
          type={visible ? 'text' : 'password'} value={value} onChange={(e) => onChange(e.target.value)}
          autoComplete={autoComplete} disabled={disabled} required minLength={showHint ? MIN_PASSWORD : undefined}
          placeholder={showHint ? `At least ${MIN_PASSWORD} characters` : 'Your password'}
        />
        <button type="button" onClick={() => setVisible((v) => !v)} aria-label={visible ? 'Hide password' : 'Show password'}>{visible ? 'Hide' : 'Show'}</button>
      </div>
      {showHint && (
        <span className={`a-hint ${value ? (long ? 'ok' : 'short') : ''}`}>
          {long ? '✓ Long enough' : value ? `${MIN_PASSWORD - value.length} more characters` : `Use at least ${MIN_PASSWORD} characters. A short sentence works well.`}
        </span>
      )}
    </label>
  )
}

export default function AuthPage({ mode }) {
  const isSignup = mode === 'signup'
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [providers, setProviders] = useState(null)

  useEffect(() => {
    // Errors from Google/GitHub sign-in come back as ?error=…
    const fromProvider = new URLSearchParams(window.location.search).get('error')
    if (fromProvider) setError(fromProvider)
    fetch(`${API}/auth/providers`).then((r) => r.json()).then(setProviders).catch(() => setProviders({}))
    // Already signed in? Go straight to the app.
    fetch(`${API}/auth/me`, { credentials: 'include' }).then((r) => { if (r.ok) window.location.replace('/app') }).catch(() => {})
  }, [])

  const submit = async (e) => {
    e.preventDefault()
    setError(''); setNotice('')
    if (isSignup && password.length < MIN_PASSWORD) { setError(`Your password must be at least ${MIN_PASSWORD} characters.`); return }
    setLoading(true)
    try {
      const res = await fetch(`${API}/auth/${isSignup ? 'signup' : 'login'}`, {
        method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(isSignup ? { name: name.trim(), email: email.trim(), password } : { email: email.trim(), password }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        const message = errorText(data.detail) || 'Something went wrong. Please try again.'
        // With email confirmation on, sign-up succeeds but asks the user to confirm first.
        if (message.startsWith('Account created')) { setNotice(message); return }
        throw new Error(message)
      }
      try { localStorage.setItem('skopli_user', JSON.stringify(data.user)) } catch { /* storage unavailable */ }
      // New accounts go on to connect their inbox; returning users go straight to the app.
      window.location.href = isSignup ? '/welcome' : '/app'
    } catch (err) {
      setError(err.message === 'Failed to fetch' ? 'Cannot reach Skopli right now. Check your connection and try again.' : err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="a-page">
      <aside className="a-side">
        <Brand/>
        <div className="a-side-body">
          <p className="a-quote">“Your contract said three revisions. <em>This is the fifth.</em>”</p>
          <div className="a-proof">
            <div className="a-proof-top"><span className="a-label">Scope check</span><span className="a-stamp">Billable</span></div>
            <p>Grace asked for online ordering, customer logins and 2 extra pages.</p>
            <div className="a-clause">§ Not included: Online ordering and payments</div>
            <div className="a-price">$1,320 <span>change order drafted</span></div>
          </div>
        </div>
        <ul className="a-points">
          <li>Checks every client request against what you agreed</li>
          <li>Drafts the change order. Nothing is sent without you</li>
          <li>Only reads email from your clients</li>
        </ul>
      </aside>

      <main className="a-main">
        <div className="a-top">
          <span className="a-mobile-brand"><Brand/></span>
        </div>

        <div className="a-card">
          <h1>{isSignup ? 'Create your account' : 'Welcome back'}</h1>
          <p className="a-sub">{isSignup ? 'Start catching unpaid work. Free while Skopli is in beta.' : 'Sign in to see what your clients asked for.'}</p>

          {error && <div className="a-alert error" role="alert">{error}</div>}
          {notice && <div className="a-alert ok" role="status">{notice} <a href="/login">Go to sign in</a></div>}

          <SocialButtons providers={providers} disabled={loading}/>
          <div className="a-or"><span>or {isSignup ? 'sign up' : 'sign in'} with email</span></div>

          <form onSubmit={submit} className="a-form" noValidate={false}>
            {isSignup && (
              <label className="a-field">
                <span>Your name</span>
                <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required disabled={loading} placeholder="Alex Morgan" maxLength={120}/>
              </label>
            )}
            <label className="a-field">
              <span>Work email</span>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required disabled={loading} placeholder="you@studio.com"/>
            </label>
            <PasswordField value={password} onChange={setPassword} autoComplete={isSignup ? 'new-password' : 'current-password'} disabled={loading} showHint={isSignup}/>

            <button type="submit" className="a-submit" disabled={loading}>
              {loading ? (isSignup ? 'Creating your account…' : 'Signing in…') : (isSignup ? 'Create account' : 'Sign in')}
              {!loading && <span aria-hidden="true">→</span>}
            </button>
          </form>

          <p className="a-switch">
            {isSignup ? 'Already have an account?' : 'New to Skopli?'}{' '}
            <a href={isSignup ? '/login' : '/signup'}>{isSignup ? 'Sign in' : 'Create an account'}</a>
          </p>

          {isSignup
            ? <p className="a-fine">By creating an account you agree to Skopli’s terms and privacy policy. Skopli only reads email from the clients you add, and never sends email for you.</p>
            : <p className="a-fine">Skopli opens your inbox read-only and only reads email from your clients.</p>}
        </div>

        <p className="a-bottom"><a href="/">← Back to the homepage</a></p>
      </main>
    </div>
  )
}
