import { useState } from 'react'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export default function AuthView({ onLoginSuccess }) {
  const [isSignUp, setIsSignUp] = useState(false)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    if (!email || !password || (isSignUp && !name)) {
      setError('Please fill in all required fields.')
      return
    }
    if (isSignUp && password.length < 12) {
      setError('Your password must be at least 12 characters long.')
      return
    }

    setLoading(true)
    try {
      const endpoint = isSignUp ? '/auth/signup' : '/auth/login'
      const payload = isSignUp ? { email, password, name } : { email, password }
      
      const res = await fetch(`${API}${endpoint}`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
      const data = await res.json()
      
      if (!res.ok) {
        const detail = Array.isArray(data.detail)
          ? data.detail.map((issue) => issue.msg).join(' ')
          : typeof data.detail === 'object'
            ? JSON.stringify(data.detail)
            : data.detail
        throw new Error(detail || 'Authentication failed. Please check credentials.')
      }

      onLoginSuccess(data.user, data.token)
    } catch (err) {
      setError(err.message || 'Unable to connect to authentication server.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="auth-container">
      <div className="auth-card">
        <div className="auth-header">
          <div className="brand-lockup brand-lockup-centered">
            <img className="brand-mark" src="/favicon.svg" alt="" aria-hidden="true" />
            <div className="wordmark">Sko<span>p</span>li</div>
          </div>
          <p className="auth-tagline">Autonomous email triage & decisions for solo consultants</p>
        </div>

        <div className="auth-tabs">
          <button
            type="button"
            className={`auth-tab ${!isSignUp ? 'active' : ''}`}
            onClick={() => { setIsSignUp(false); setError('') }}
          >
            Sign In
          </button>
          <button
            type="button"
            className={`auth-tab ${isSignUp ? 'active' : ''}`}
            onClick={() => { setIsSignUp(true); setError('') }}
          >
            Create Account
          </button>
        </div>

        {error && <div className="auth-error">{error}</div>}

        <form onSubmit={handleSubmit} className="auth-form">
          {isSignUp && (
            <div className="form-group">
              <label>Your Name</label>
              <input
                type="text"
                placeholder="e.g. Alex Morgan"
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={loading}
                required={isSignUp}
              />
            </div>
          )}

          <div className="form-group">
            <label>Work Email</label>
            <input
              type="email"
              placeholder="alex@consulting.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={loading}
              required
            />
          </div>

          <div className="form-group">
            <label>Password</label>
              <input
                type="password"
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={loading}
                required
                minLength={isSignUp ? 12 : undefined}
              />
              {isSignUp && <span className="form-hint">Use at least 12 characters.</span>}
          </div>

          <button type="submit" className="btn-auth-primary" disabled={loading}>
            {loading ? 'Authenticating…' : isSignUp ? 'Create My Account →' : 'Sign In to Skopli →'}
          </button>
        </form>

        <div className="auth-footer-badge">
          AWS "Agents for Humans" Hackathon · Powered by Strands Agents SDK
        </div>
      </div>
    </div>
  )
}
