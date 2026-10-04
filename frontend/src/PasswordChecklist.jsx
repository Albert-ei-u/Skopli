// Live password requirements, matching the backend rules (backend/app/password_rules.py).
export const MIN_PASSWORD = 12

const COMMON_WORDS = ['password', 'passwd', 'qwerty', 'qwertyuiop', 'letmein', 'welcome', 'iloveyou', 'admin', 'administrator',
  'abc', 'abcdef', 'monkey', 'dragon', 'master', 'superman', 'football', 'baseball', 'sunshine', 'princess',
  'trustno', 'changeme', 'secret', 'login', 'skopli', 'asdfghjkl', 'zxcvbnm', 'qazwsx']
const LEET = { '@': 'a', '4': 'a', '0': 'o', '$': 's', '5': 's', '3': 'e', '1': 'i', '!': 'i', '7': 't' }

function isCommon(password) {
  const lower = password.toLowerCase()
  if (new Set(lower).size <= 3 || /^\d+$/.test(lower) || /^(0123456789|1234567890|123456789012)/.test(lower)) return true
  const lettersKept = lower.replace(/[^a-z]/g, '')
  const stem = lower.replace(/[\W\d_]+$/, '')
  const decoded = [...stem].map((ch) => LEET[ch] || ch).join('').replace(/[^a-z]/g, '')
  return COMMON_WORDS.includes(lettersKept) || COMMON_WORDS.includes(decoded)
}

function containsPersonal(password, email, name) {
  const lower = password.toLowerCase()
  const parts = [email ? email.split('@')[0].toLowerCase() : '', ...String(name || '').toLowerCase().split(/\s+/)]
  return parts.some((p) => p && p.length >= 3 && lower.includes(p))
}

export function passwordChecks(password, { email = '', name = '' } = {}) {
  return [
    { id: 'length', label: `At least ${MIN_PASSWORD} characters`, ok: password.length >= MIN_PASSWORD },
    { id: 'mix', label: 'Contains a letter and a number', ok: /[a-z]/i.test(password) && /\d/.test(password) },
    { id: 'common', label: 'Not a common password', ok: password.length > 0 && !isCommon(password) },
    { id: 'personal', label: 'Doesn’t contain your name or email', ok: password.length > 0 && !containsPersonal(password, email, name) },
  ]
}

// 0–4, for the bar. Length does most of the work; variety adds a little.
function strength(password, allOk) {
  if (!password) return 0
  let score = password.length >= 16 ? 3 : password.length >= MIN_PASSWORD ? 2 : 1
  const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^a-z0-9]/i].filter((r) => r.test(password)).length
  if (kinds >= 3 || /\s/.test(password)) score += 1
  return allOk ? Math.min(score, 4) : Math.min(score, 1)
}
const LEVELS = ['', 'Weak', 'Fair', 'Strong', 'Very strong']

export function passwordIsValid(password, context) {
  return passwordChecks(password, context).every((c) => c.ok)
}

export default function PasswordChecklist({ password, email, name, extra = [] }) {
  const checks = [...passwordChecks(password, { email, name }), ...extra]
  const allOk = checks.every((c) => c.ok !== false)
  const level = strength(password, allOk)
  return (
    <div className="a-pwcheck" aria-live="polite">
      <div className={`a-meter level-${level}`} aria-hidden="true"><i/><i/><i/><i/></div>
      <span className={`a-meter-label level-${level}`}>{password ? LEVELS[level] : 'Password strength'}</span>
      <ul>
        {checks.map((c) => (
          <li key={c.id} className={password && c.ok !== null ? (c.ok ? 'ok' : 'no') : ''}>
            <span aria-hidden="true">{password && c.ok !== null ? (c.ok ? '✓' : '✗') : '•'}</span>{c.label}
          </li>
        ))}
      </ul>
      <p className="a-pwtip">Tip: a short sentence like “blue cakes on 3 trains” is strong and easy to remember.</p>
    </div>
  )
}
