import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { PLANS, CURRENT_PLAN } from './plans'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

const request = (method) => (path, body) => fetch(`${API}${path}`, {
  method, credentials: 'include',
  headers: body ? { 'Content-Type': 'application/json' } : undefined,
  body: body ? JSON.stringify(body) : undefined,
}).then(async (r) => {
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail
    const error = new Error(Array.isArray(detail) ? detail.map((d) => d.msg).join(' ') : detail || r.statusText)
    error.status = r.status
    throw error
  }
  return r.json()
})
const api = { get: request('GET'), post: request('POST'), del: request('DELETE') }


const NAV = [
  { id: 'overview', label: 'Overview', icon: 'home' },
  { id: 'inbox', label: 'Inbox', icon: 'inbox' },
  { id: 'clients', label: 'Clients', icon: 'users' },
  { id: 'invoices', label: 'Invoices', icon: 'dollar' },
]
const NAV_ACCOUNT = [
  { id: 'billing', label: 'Plan & billing', icon: 'card' },
  { id: 'settings', label: 'Settings', icon: 'settings' },
]
const VIEWS = [...NAV, ...NAV_ACCOUNT].map((n) => n.id)
const FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'attention', label: 'Your call' },
  { id: 'extras', label: 'Billable' },
  { id: 'drafts', label: 'Drafts' },
]

// Which Pro features this account has, and a shortcut to the plans page (for lock prompts).
const PlanContext = createContext({ features: [], go: () => {} })
function usePlan() {
  const { features, go, loaded } = useContext(PlanContext)
  return { has: (f) => !loaded || features.includes(f), go }
}

function LockedNote({ feature, children }) {
  const { go } = usePlan()
  return (
    <div className="locked-note">
      <span className="lock-badge">🔒 Pro</span>
      <span>{children}</span>
      <button className="btn sm" onClick={() => go('billing')}>Upgrade</button>
    </div>
  )
}

const VERDICT = {
  in_scope: { tag: 'In scope', sub: 'covered' },
  out_of_scope: { tag: 'Billable', sub: 'extra work' },
  unclear: { tag: 'Unclear', sub: 'your call' },
  no_scope: { tag: 'No scope', sub: 'on file' },
  accepted: { tag: 'Accepted', sub: 'change order' },
  declined: { tag: 'Declined', sub: 'not going ahead' },
}
const STATUS = { open: 'Open', drafted: 'Draft ready', needs_human: 'Waiting on you', resolved: 'Done' }

const money = (value) => `$${Number(value || 0).toLocaleString(undefined, { maximumFractionDigits: 0 })}`
const shortDate = (value) => value ? new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : '—'
const titleCase = (value = '') => value.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase())
const lines = (text) => (text || '').split('\n').map((l) => l.trim()).filter(Boolean)
const hueFor = (name = '') => [...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 20)
const initials = (name = '') => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('') || '?'
const sentence = (text = '') => text ? text[0].toUpperCase() + text.slice(1) : ''
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

const readTheme = () => { try { return localStorage.getItem('skopli_theme') || '' } catch { return '' } }
const writeTheme = (t) => { try { t ? localStorage.setItem('skopli_theme', t) : localStorage.removeItem('skopli_theme') } catch { /* storage unavailable */ } }

const ICONS = {
  home: 'M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z',
  inbox: 'M3 13h5l1.5 3h5L16 13h5M5.5 5h13L21 13v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-6z',
  users: 'M16 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 18.5V20M10 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M20 20v-1.5a3.5 3.5 0 0 0-2.5-3.35M15.5 4.15a3.5 3.5 0 0 1 0 6.7',
  card: 'M3 6.5A1.5 1.5 0 0 1 4.5 5h15A1.5 1.5 0 0 1 21 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5zM3 10h18M7 15h3',
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14M20 20l-3.5-3.5',
  play: 'M7 4.5v15l12-7.5z',
  refresh: 'M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7',
  menu: 'M4 6h16M4 12h16M4 18h16',
  check: 'M5 12.5 10 17 19 7',
  dollar: 'M12 3v18M16.5 7.5c0-1.9-2-3-4.5-3s-4.5 1.2-4.5 3.2c0 4.6 9 2.4 9 7 0 2-2 3.3-4.5 3.3s-4.5-1.2-4.5-3',
  alert: 'M12 9v4M12 17h.01M10.3 3.9 2.4 17.5A2 2 0 0 0 4.1 20.5h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0',
  pen: 'M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16zM13.5 6.5l4 4',
  mail: 'M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1M3 7l9 6 9-6',
  copy: 'M9 9h10v11H9zM5 15V4h10',
  logout: 'M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 16l-4-4 4-4M6 12h11',
  plus: 'M12 5v14M5 12h14',
}
function Icon({ name, size }) {
  return <svg className="i" viewBox="0 0 24 24" style={size ? { width: size, height: size } : undefined} aria-hidden="true"><path d={ICONS[name]}/></svg>
}

function Avatar({ name, square }) {
  return <span className={`avatar ${square ? 'sq' : ''}`} style={{ '--hue': hueFor(name) }} aria-hidden="true">{initials(name)}</span>
}

function Tag({ verdict, ask }) {
  if (ask) return <span className="tag ask">Your call</span>
  if (!verdict) return null
  return <span className={`tag ${verdict}`}>{VERDICT[verdict]?.tag || titleCase(verdict)}</span>
}

/* ─── Motion helpers ─── */

const prefersReducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

// Animates a number from its previous value to `value` (ease-out), so new totals visibly climb.
function useCountUp(value, duration = 900) {
  const target = Number(value) || 0
  const [shown, setShown] = useState(target)
  const from = useRef(target)
  useEffect(() => {
    const start = from.current
    if (start === target || prefersReducedMotion()) { from.current = target; setShown(target); return }
    let frame
    const t0 = performance.now()
    const tick = (now) => {
      const p = Math.min(1, (now - t0) / duration)
      const eased = 1 - Math.pow(1 - p, 3)
      setShown(start + (target - start) * eased)
      if (p < 1) frame = requestAnimationFrame(tick)
      else from.current = target
    }
    frame = requestAnimationFrame(tick)
    return () => { cancelAnimationFrame(frame); from.current = target }
  }, [target, duration])
  return shown
}

function CountUp({ value, format = (n) => Math.round(n).toLocaleString() }) {
  const shown = useCountUp(value)
  return <>{format(shown)}</>
}

/* ─── Pagination ─── */

const PAGE_SIZE = 10

// Pages through `items`; jumps back to page 1 whenever `resetKey` changes (filter, search…).
function usePaged(items, resetKey, pageSize = PAGE_SIZE) {
  const [page, setPage] = useState(1)
  useEffect(() => { setPage(1) }, [resetKey])
  const pages = Math.max(1, Math.ceil(items.length / pageSize))
  const current = Math.min(page, pages)
  return { page: current, pages, setPage, total: items.length, pageSize, items: items.slice((current - 1) * pageSize, current * pageSize) }
}

function pageList(page, pages) {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1)
  const set = new Set([1, pages, page - 1, page, page + 1].filter((p) => p >= 1 && p <= pages))
  const sorted = [...set].sort((a, b) => a - b)
  return sorted.flatMap((p, i) => (i && p - sorted[i - 1] > 1 ? ['…', p] : [p]))
}

function Pagination({ page, pages, setPage, total, pageSize, noun }) {
  if (total <= pageSize) return null
  const from = (page - 1) * pageSize + 1, to = Math.min(page * pageSize, total)
  return (
    <nav className="pagination" aria-label={`${noun} pages`}>
      <span className="muted">{from}–{to} of {total} {noun}</span>
      <div className="pages">
        <button className="btn sm" onClick={() => setPage(page - 1)} disabled={page === 1} aria-label="Previous page">‹ Prev</button>
        {pageList(page, pages).map((p, i) => p === '…'
          ? <span key={`gap${i}`} className="gap">…</span>
          : <button key={p} className={`btn sm page ${p === page ? 'primary' : 'quiet'}`} aria-current={p === page ? 'page' : undefined} onClick={() => setPage(p)}>{p}</button>)}
        <button className="btn sm" onClick={() => setPage(page + 1)} disabled={page === pages} aria-label="Next page">Next ›</button>
      </div>
    </nav>
  )
}

/* ─── Inbox pieces ─── */

function Row({ email, selected, needsDecision, onSelect, index = 0 }) {
  const billable = email.scope_verdict === 'out_of_scope'
  return (
    <button className={`row ${selected ? 'selected' : ''} ${billable ? 'billable' : ''}`} style={{ '--i': Math.min(index, 12) }} data-id={email.request_id} aria-pressed={selected} onClick={() => onSelect(email.request_id)}>
      <Avatar name={email.client_name} square/>
      <span className="row-main">
        <span className="row-top"><span className="row-client">{email.client_name || 'Unknown sender'}</span><span className="row-date">{shortDate(email.created_at)}</span></span>
        <span className="row-subject">{email.summary || 'No subject'}</span>
        <span className="row-meta">
          <Tag verdict={email.scope_verdict} ask={needsDecision}/>
          <span className="type">{STATUS[email.status] || titleCase(email.status)}</span>
          {billable && <span className="row-amount">{email.est_amount ? money(email.est_amount) : 'Unpriced'}</span>}
        </span>
      </span>
    </button>
  )
}

function PriceForm({ initialHours, submitLabel, onSubmit }) {
  const [hours, setHours] = useState(initialHours ?? '')
  const [amount, setAmount] = useState('')
  const submit = (e) => {
    e.preventDefault()
    onSubmit({ hours: hours === '' ? null : Number(hours), amount: amount === '' ? null : Number(amount) })
  }
  return (
    <form className="price-form" onSubmit={submit}>
      <label className="field"><span>Hours</span><input type="number" min="0" step="0.5" value={hours} onChange={(e) => setHours(e.target.value)} placeholder="4"/></label>
      <label className="field"><span>Or fixed price ($)</span><input type="number" min="0" step="1" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="Uses client rate"/></label>
      <button className="btn money" type="submit">{submitLabel}</button>
    </form>
  )
}

function DraftEditor({ draft, onSaveDraft, onDraftToGmail, showToast }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(draft.body)
  const [busy, setBusy] = useState('')
  useEffect(() => { setText(draft.body) }, [draft.body])
  const save = async () => { setBusy('save'); const okay = await onSaveDraft(draft.draft_id, text); setBusy(''); if (okay) setEditing(false) }
  const toGmail = async () => { setBusy('gmail'); await onDraftToGmail(draft.draft_id); setBusy('') }
  return editing ? (
    <div className="draft-edit">
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={12} aria-label="Edit the reply" autoFocus/>
      <div className="actions">
        <button className="btn primary" onClick={save} disabled={!!busy || !text.trim()}>{busy === 'save' ? 'Saving…' : 'Save changes'}</button>
        <button className="btn quiet" onClick={() => { setText(draft.body); setEditing(false) }}>Cancel</button>
      </div>
    </div>
  ) : (
    <>
      <div className="letter">{draft.body}</div>
      <div className="actions draft-actions">
        <button className="btn sm" onClick={() => setEditing(true)}><Icon name="pen" size={14}/>Edit reply</button>
        <button className="btn sm" onClick={toGmail} disabled={!!busy}><Icon name="mail" size={14}/>{busy === 'gmail' ? 'Saving…' : 'Save to Gmail Drafts'}</button>
      </div>
    </>
  )
}

function ChangeOrderActions({ email, onExtra, showToast }) {
  const [busy, setBusy] = useState('')
  const [link, setLink] = useState('')
  const { has, go } = usePlan()
  const act = async (kind) => { setBusy(kind); await onExtra(email.request_id, kind); setBusy('') }
  const approval = async (send) => {
    if (!has('client_approval')) { showToast('Client approval links are included with Pro and Studio.', 'error'); go('billing'); return }
    setBusy(send ? 'send' : 'copy')
    try {
      const r = await api.post(`/requests/${email.request_id}/approval-link${send ? '?send=true' : ''}`, {})
      setLink(r.link)
      if (send) showToast(`Approval link emailed to ${r.to}. You'll see their answer here.`)
      else { await navigator.clipboard.writeText(r.link).catch(() => {}); showToast('Approval link copied. Paste it into your reply.') }
    } catch (e) { showToast(e.message, 'error') } finally { setBusy('') }
  }
  return (
    <div className="change-order">
      <span className="label">Did the client agree?</span>
      <p>When they say yes, Skopli adds this to their agreement and fee, and logs it as billable.</p>
      <div className="actions">
        <button className="btn money" onClick={() => act('accept')} disabled={!!busy}><Icon name="check" size={14}/>{busy === 'accept' ? 'Adding…' : `Client accepted · ${money(email.est_amount)}`}</button>
        <button className="btn quiet" onClick={() => act('decline')} disabled={!!busy}>{busy === 'decline' ? 'Saving…' : 'Client declined'}</button>
      </div>
      <div className="approval-row">
        <span>Or let the client decide themselves:</span>
        <button className="btn sm" onClick={() => approval(true)} disabled={!!busy}>{!has('client_approval') && <span className="lock-badge">🔒</span>}<Icon name="mail" size={14}/>{busy === 'send' ? 'Sending…' : 'Email approval link'}</button>
        <button className="btn sm quiet" onClick={() => approval(false)} disabled={!!busy}>{!has('client_approval') && <span className="lock-badge">🔒</span>}<Icon name="copy" size={14}/>{busy === 'copy' ? 'Creating…' : 'Copy link'}</button>
      </div>
      {link && <div className="clause" style={{ marginTop: 10, overflowWrap: 'anywhere' }}>{link}</div>}
    </div>
  )
}

function CaseFile({ email, escalation, draft, onResolve, onPrice, onExtra, onSaveDraft, onDraftToGmail, showToast }) {
  const caseKeys = useRef(null)
  const [billing, setBilling] = useState(false)
  const [page, setPageState] = useState(0)
  const [direction, setDirection] = useState('next')
  const [copied, setCopied] = useState(false)
  const setPage = (i) => { setDirection(i < page ? 'prev' : 'next'); setPageState(i) }
  if (!email) {
    return <aside className="card casefile"><div className="empty"><div className="empty-icon"><Icon name="mail"/></div><h3>No email selected</h3><p>Pick an email to see the scope check and the reply Skopli drafted.</p></div></aside>
  }
  const v = email.scope_verdict
  const copy = () => navigator.clipboard.writeText(draft.body).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1800) }, () => showToast('Could not copy the draft.', 'error'))

  // The detail is split into pages you step through instead of one long scroll.
  const pages = [
    escalation && { id: 'decision', label: 'Your decision', body: (
      <div className={`decision ${escalation.urgency === 'urgent' ? 'urgent' : ''}`}>
        <span className="label">Needs your call{escalation.reason && escalation.reason.length <= 32 ? ` · ${escalation.reason}` : ''}</span>
        <h3>{escalation.human_prompt}</h3>
        {billing
          ? <PriceForm submitLabel="Record extra" onSubmit={(p) => onResolve(escalation.flag_id, { decision: 'billable', ...p })}/>
          : <div className="actions">
              <button className="btn money" onClick={() => setBilling(true)}><Icon name="dollar"/>Billable extra</button>
              <button className="btn" onClick={() => onResolve(escalation.flag_id, { decision: 'in_scope' })}>It's in scope</button>
              <button className="btn quiet" onClick={() => onResolve(escalation.flag_id, { decision: 'dismiss' })}>Dismiss</button>
            </div>}
      </div>
    ) },
    v && { id: 'scope', label: 'Scope check', body: (
      <>
        {email.scope_reason && <p className="verdict-reason">{sentence(email.scope_reason)}</p>}
        {email.contract_ref && <div className={`clause ${v}`}>§ {email.contract_ref}</div>}
        {(v === 'out_of_scope' || v === 'accepted') && (email.est_amount
          ? <div className="price-tag"><strong>{money(email.est_amount)}</strong><span>{v === 'accepted' ? 'agreed with the client' : email.est_hours ? `${email.est_hours} h estimated` : 'fixed price'}</span></div>
          : <PriceForm key={email.request_id} initialHours={email.est_hours} submitLabel="Set price" onSubmit={(p) => onPrice(email.request_id, p)}/>)}
        {v === 'out_of_scope' && email.est_amount > 0 && <ChangeOrderActions email={email} onExtra={onExtra} showToast={showToast}/>}
      </>
    ) },
    draft && { id: 'draft', label: 'Draft reply', action: <button className={`btn sm ${copied ? 'copied' : ''}`} onClick={copy}><Icon name={copied ? 'check' : 'copy'} size={14}/>{copied ? 'Copied' : 'Copy'}</button>, body: <DraftEditor draft={draft} onSaveDraft={onSaveDraft} onDraftToGmail={onDraftToGmail} showToast={showToast}/> },
    email.body && { id: 'original', label: 'Original email', body: <p className="original">{email.body}</p> },
  ].filter(Boolean)
  const current = Math.min(page, Math.max(0, pages.length - 1))
  const shown = pages[current]

  return (
    <aside className="card casefile paged" ref={caseKeys} data-pages={pages.length} data-current={current}
      onKeyDown={(e) => { if (e.key === 'ArrowRight' && current < pages.length - 1) setPage(current + 1); if (e.key === 'ArrowLeft' && current > 0) setPage(current - 1) }}>
      <div className="case-head">
        <div style={{ minWidth: 0 }}>
          <span className="label">{titleCase(email.type)} · {shortDate(email.created_at)}</span>
          <h2>{email.summary || 'No subject'}</h2>
          <div className="case-from"><Avatar name={email.client_name}/><div style={{ minWidth: 0 }}><b>{email.client_name}</b>{email.sender && email.sender !== email.client_name && <span>{email.sender}</span>}</div></div>
        </div>
        {v && <span className={`stamp ${v}`}>{VERDICT[v]?.tag}<small>{VERDICT[v]?.sub}</small></span>}
      </div>

      {pages.length > 0 && <>
        <div className="case-tabs" role="tablist">
          {pages.map((p, i) => (
            <button key={p.id} role="tab" aria-selected={i === current} className={`case-tab ${i === current ? 'active' : ''}`} onClick={() => setPage(i)}>
              <span className="mono">{i + 1}</span>{p.label}
            </button>
          ))}
        </div>
        <section className={`case-page from-${direction}`} role="tabpanel" key={shown.id}>
          {shown.action && <div className="case-page-action">{shown.action}</div>}
          {shown.body}
        </section>
        <div className="case-nav">
          <button className="btn sm" onClick={() => setPage(current - 1)} disabled={current === 0}>‹ {current > 0 ? pages[current - 1].label : 'Previous'}</button>
          <span className="muted mono">{current + 1} / {pages.length}</span>
          <button className="btn sm" onClick={() => setPage(current + 1)} disabled={current === pages.length - 1}>{current < pages.length - 1 ? pages[current + 1].label : 'Next'} ›</button>
        </div>
      </>}
    </aside>
  )
}

/* ─── Pages ─── */

function OverviewPage({ user, requests, lists, summary, clients, emailStatus, escalationFor, openEmail, go, runCycle, running, billing }) {
  const steps = [
    { done: !!emailStatus?.configured, title: 'Connect your inbox', text: emailStatus?.configured ? emailStatus.address : 'Skopli reads client email from your own inbox.', action: ['Open settings', () => go('settings')] },
    { done: clients.length > 0, title: 'Add your client agreements', text: 'What each client is paying for, and what they aren’t.', action: ['Add clients', () => go('clients')] },
    { done: requests.length > 0, title: 'Run your first scope check', text: 'Skopli reads new client email and checks every request.', action: ['Check inbox', runCycle] },
  ]
  const done = steps.filter((s) => s.done).length
  const firstName = (user.name || 'there').split(' ')[0]

  return (
    <>
      <div className="page-title">
        <div><h1>Welcome back, {firstName}</h1><p>Here's what your clients asked for, and what it's worth.</p></div>
      </div>

      {billing?.entitlements?.tier === 'none' && (
        <section className="card notice-bad trial-ended">
          <span>Your free trial has ended. Your clients and results are safe. Choose a plan to keep checking client email.</span>
          <button className="btn money" onClick={() => go('billing')}>Choose a plan</button>
        </section>
      )}
      {done < steps.length && (
        <section className="card setup">
          <div className="setup-intro">
            <span className="label">Get started · {done}/{steps.length}</span>
            <h2>Finish setting up Skopli</h2>
            <p>Three steps and Skopli starts catching unpaid work for you.</p>
            <div className="progress"><i style={{ width: `${(done / steps.length) * 100}%` }}/></div>
          </div>
          <div>
            {steps.map((s) => (
              <div key={s.title} className={`step ${s.done ? 'done' : ''}`}>
                <span className="tick"><Icon name="check"/></span>
                <div style={{ minWidth: 0 }}><strong>{s.title}</strong><p>{s.text}</p></div>
                {!s.done && <button className="btn sm" onClick={s.action[1]} disabled={running}>{s.action[0]}</button>}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="kpis">
        <button className="card kpi hero" onClick={() => go('inbox', 'extras')}>
          <span className="kpi-top"><span className="label">Recovered revenue</span><Icon name="dollar"/></span>
          <strong><CountUp value={summary?.extras_amount} format={money}/></strong>
          <small>{plural(summary?.extras_count || 0, 'billable extra')}{summary?.unpriced_extras ? ` · ${summary.unpriced_extras} unpriced` : ''}</small>
        </button>
        <button className="card kpi" onClick={() => go('inbox', 'attention')}>
          <span className="kpi-top"><span className="label">Waiting on you</span><Icon name="alert"/></span>
          <strong><CountUp value={lists.attention.length}/></strong><small>{lists.attention.length ? 'decisions to make' : 'all caught up'}</small>
        </button>
        <button className="card kpi" onClick={() => go('inbox', 'drafts')}>
          <span className="kpi-top"><span className="label">Drafts ready</span><Icon name="pen"/></span>
          <strong><CountUp value={lists.drafts.length}/></strong><small>replies to review</small>
        </button>
        <button className="card kpi" onClick={() => go('inbox', 'all')}>
          <span className="kpi-top"><span className="label">Emails checked</span><Icon name="mail"/></span>
          <strong><CountUp value={requests.length}/></strong><small>across {plural(clients.length, 'client')}</small>
        </button>
      </section>

      <div className="grid-2">
        <section className="card">
          <div className="card-head"><div><h2>Waiting on you</h2><p>Skopli couldn't decide these alone.</p></div><button className="btn sm quiet" onClick={() => go('inbox', 'attention')}>View all</button></div>
          {lists.attention.length === 0
            ? <div className="mini-empty">Nothing needs you right now.</div>
            : lists.attention.slice(0, 5).map((r) => (
              <button key={r.request_id} className="mini-row" onClick={() => openEmail(r.request_id, 'attention')}>
                <Avatar name={r.client_name} square/>
                <span style={{ minWidth: 0 }}><strong>{r.client_name}</strong><span className="sub">{escalationFor(r.request_id)?.human_prompt || r.summary}</span></span>
                <Tag ask/>
              </button>
            ))}
        </section>
        <section className="card">
          <div className="card-head"><div><h2>Billable extras</h2><p>Work outside what clients agreed to.</p></div><button className="btn sm quiet" onClick={() => go('inbox', 'extras')}>View all</button></div>
          {lists.extras.length === 0
            ? <div className="mini-empty">No scope creep caught yet.</div>
            : lists.extras.slice(0, 5).map((r) => (
              <button key={r.request_id} className="mini-row" onClick={() => openEmail(r.request_id, 'extras')}>
                <Avatar name={r.client_name} square/>
                <span style={{ minWidth: 0 }}><strong>{r.client_name}</strong><span className="sub">{r.summary}</span></span>
                <span className="amount billable">{r.est_amount ? money(r.est_amount) : '—'}</span>
              </button>
            ))}
        </section>
      </div>
    </>
  )
}

function InboxPage({ filter, setFilter, lists, visible, loading, selected, setSelectedId, escalationFor, drafts, onResolve, onPrice, onExtra, onSaveDraft, onDraftToGmail, showToast, runCycle, running, search }) {
  const paged = usePaged(visible, `${filter}|${search}`)
  return (
    <>
      <div className="page-title">
        <div><h1>Inbox</h1><p>Every client email, checked against what you agreed.</p></div>
        <div className="filters" role="tablist">
          {FILTERS.map((f) => (
            <button key={f.id} role="tab" aria-selected={filter === f.id} className={`filter ${filter === f.id ? 'active' : ''}`} onClick={() => setFilter(f.id)}>
              {f.label}<span className="count">{lists[f.id].length}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="inbox">
        <section className="card list">
          {loading
            ? [0, 1, 2, 3].map((i) => <div key={i} className="skel"><i style={{ width: '35%' }}/><i style={{ width: '80%' }}/></div>)
            : visible.length === 0
              ? <div className="empty"><div className="empty-icon"><Icon name="inbox"/></div><h3>{lists.all.length ? 'Nothing here' : 'Your inbox is clear'}</h3><p>{search ? `No emails match “${search}”.` : lists.all.length ? 'No emails in this view.' : 'Check your inbox to read new client email.'}</p>{!lists.all.length && <div className="actions"><button className="btn primary" onClick={runCycle} disabled={running}><Icon name="play"/>Check inbox</button></div>}</div>
              : paged.items.map((email, i) => <Row key={email.request_id} index={i} email={email} selected={selected?.request_id === email.request_id} needsDecision={!!escalationFor(email.request_id)} onSelect={setSelectedId}/>)}
          <Pagination {...paged} noun="emails"/>
        </section>
        <CaseFile
          key={selected?.request_id}
          email={selected}
          escalation={selected && escalationFor(selected.request_id)}
          draft={selected && drafts.find((d) => d.request_id === selected.request_id)}
          onResolve={onResolve} onPrice={onPrice} onExtra={onExtra} onSaveDraft={onSaveDraft} onDraftToGmail={onDraftToGmail} showToast={showToast}
        />
      </div>
    </>
  )
}

const EMPTY_CLIENT = { name: '', contact_emails: '', pricing_model: 'fixed', hourly_rate: 0, project_fee: 0, revisions_included: 0, revisions_used: 0, deliverables: '', exclusions: '', notes: '' }

function ContractUpload({ onFilled }) {
  const { has } = usePlan()
  if (!has('contract_upload')) return <LockedNote feature="contract_upload">Upload a contract and let AI fill in the agreement. Included with Pro and Studio.</LockedNote>
  return <ContractUploadInner onFilled={onFilled}/>
}

function ContractUploadInner({ onFilled }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const input = useRef(null)
  const read = async (file) => {
    if (!file) return
    setBusy(true); setError('')
    const body = new FormData()
    body.append('file', file)
    try {
      const r = await fetch(`${API}/clients/extract`, { method: 'POST', credentials: 'include', body })
      const data = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Couldn’t read that file.')
      onFilled(data, file.name)
    } catch (e) { setError(e.message === 'Failed to fetch' ? 'Cannot reach Skopli right now.' : e.message) }
    finally { setBusy(false); if (input.current) input.current.value = '' }
  }
  return (
    <div className={`contract-drop ${dragging ? 'dragging' : ''}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)}
      onDrop={(e) => { e.preventDefault(); setDragging(false); read(e.dataTransfer.files?.[0]) }}>
      <div>
        <strong>{busy ? 'Reading your contract…' : 'Have the contract or proposal? Let Skopli fill this in.'}</strong>
        <span>{busy ? 'This takes a few seconds.' : 'Drop a PDF here or choose a file. You’ll review everything before saving.'}</span>
        {error && <span className="contract-error">{error}</span>}
      </div>
      <button type="button" className="btn" onClick={() => input.current?.click()} disabled={busy}>
        <span className={busy ? 'spin' : ''} style={{ display: 'grid' }}><Icon name={busy ? 'refresh' : 'plus'} size={14}/></span>{busy ? 'Reading…' : 'Upload contract'}
      </button>
      <input ref={input} type="file" accept=".pdf,.txt,application/pdf,text/plain" hidden onChange={(e) => read(e.target.files?.[0])}/>
    </div>
  )
}

function ClientEditor({ client, onSave, onCancel, onDelete, showToast }) {
  const [form, setForm] = useState({ ...EMPTY_CLIENT, ...client })
  const [saving, setSaving] = useState(false)
  const fillFromContract = (data, filename) => {
    // Keep anything already typed in; fill the rest from the contract.
    const untouched = (k, v) => v === '' || v === 0 || v === null || v === undefined || (k === 'pricing_model' && !client?.client_id && v === 'fixed')
    setForm((f) => Object.fromEntries(Object.entries({ ...f }).map(([k, v]) => [k, untouched(k, v) && data[k] !== undefined && data[k] !== '' ? data[k] : v])))
    showToast(`Filled in from ${filename}. Check everything, then save.`)
  }
  const set = (field) => (e) => setForm((f) => ({ ...f, [field]: e.target.type === 'number' ? Number(e.target.value) : e.target.value }))
  const submit = async (e) => {
    e.preventDefault()
    setSaving(true)
    try { await onSave(form) } finally { setSaving(false) }
  }
  return (
    <form onSubmit={submit} className="grid-2">
      <div className="span-2"><ContractUpload onFilled={fillFromContract}/></div>
      <section className="card">
        <div className="card-head"><div><h2>Client details</h2><p>How Skopli recognises them, and how you bill.</p></div></div>
        <div className="card-body stack">
          <label className="field"><span>Client name</span><input required value={form.name} onChange={set('name')} placeholder="Acme Corp" autoFocus/></label>
          <label className="field"><span>Emails or domain <small>· comma separated</small></span><input value={form.contact_emails} onChange={set('contact_emails')} placeholder="sarah@acme.com, acme.com"/></label>
          <div className="grid-form">
            <label className="field"><span>Pricing model</span><select value={form.pricing_model} onChange={set('pricing_model')}><option value="fixed">Fixed price</option><option value="retainer">Retainer</option><option value="hourly">Hourly</option></select></label>
            <label className="field"><span>Project fee ($)</span><input type="number" min="0" value={form.project_fee} onChange={set('project_fee')}/></label>
            <label className="field"><span>Rate for extras ($/h)</span><input type="number" min="0" value={form.hourly_rate} onChange={set('hourly_rate')}/></label>
            <label className="field"><span>Revisions used / included</span><span className="pair"><input type="number" min="0" value={form.revisions_used} onChange={set('revisions_used')} aria-label="Revisions used"/>/<input type="number" min="0" value={form.revisions_included} onChange={set('revisions_included')} aria-label="Revisions included"/></span></label>
          </div>
          <label className="field"><span>Notes</span><textarea rows="3" value={form.notes} onChange={set('notes')}/></label>
        </div>
      </section>
      <section className="card">
        <div className="card-head"><div><h2>The agreement</h2><p>Paste from your contract or SOW.</p></div></div>
        <div className="card-body stack">
          <label className="field"><span>Included <small>· one deliverable per line</small></span><textarea rows="7" value={form.deliverables} onChange={set('deliverables')} placeholder={'Homepage + 4 inner pages\n2 analytics dashboards for sales\nResponsive build in Webflow'}/></label>
          <label className="field"><span>Not included <small>· one per line</small></span><textarea rows="5" value={form.exclusions} onChange={set('exclusions')} placeholder={'Copywriting\nOngoing maintenance\nDashboards for other teams'}/></label>
        </div>
        <div className="form-foot">
          <button className="btn primary" type="submit" disabled={saving}>{saving ? 'Saving…' : 'Save client'}</button>
          <button className="btn quiet" type="button" onClick={onCancel}>Cancel</button>
          <span className="spacer"/>
          {client?.client_id && <button className="btn danger" type="button" onClick={() => onDelete(client)}>Delete</button>}
        </div>
      </section>
    </form>
  )
}

function ClientsPage({ clients, summary, reload, showToast, billing, go }) {
  const [editing, setEditing] = useState(null)
  const paged = usePaged(clients, clients.length)
  const stats = Object.fromEntries((summary?.clients || []).map((c) => [c.client_id, c]))

  const save = async (form) => {
    try { await api.post('/clients', form); showToast('Client saved.'); setEditing(null); reload() }
    catch (e) { showToast(e.message, 'error') }
  }
  const remove = async (client) => {
    if (!window.confirm(`Delete ${client.name} and their agreement?`)) return
    try { await api.del(`/clients/${client.client_id}`); showToast('Client deleted.'); setEditing(null); reload() }
    catch (e) { showToast(e.message, 'error') }
  }
  const loadSamples = async () => {
    try { const r = await api.post('/clients/sample'); showToast(`Added ${plural(r.added, 'example client')}.`); reload() }
    catch (e) { showToast(e.message, 'error') }
  }

  return (
    <>
      <div className="page-title">
        <div><h1>{editing ? (editing.client_id ? editing.name : 'New client') : 'Clients'}</h1><p>{editing ? 'Skopli checks every request from this client against this agreement.' : 'What each client agreed to. Skopli checks every request against these.'}</p></div>
        {!editing && (billing?.entitlements && !billing.entitlements.can_add_client
          ? <button className="btn primary" onClick={() => go('billing')} title="Your plan's client limit is reached"><Icon name="plus"/>Upgrade to add clients</button>
          : <button className="btn primary" onClick={() => setEditing({})}><Icon name="plus"/>Add client</button>)}
      </div>

      {editing && <ClientEditor client={editing} onSave={save} onCancel={() => setEditing(null)} onDelete={remove} showToast={showToast}/>}

      {!editing && clients.length === 0 && (
        <section className="card"><div className="empty">
          <div className="empty-icon"><Icon name="users"/></div>
          <h3>No clients yet</h3>
          <p>Add each client and what's included in their project. Without it Skopli can't tell scope creep from agreed work.</p>
          <div className="actions"><button className="btn primary" onClick={() => setEditing({})}><Icon name="plus"/>Add your first client</button><button className="btn" onClick={loadSamples}>Load examples</button></div>
        </div></section>
      )}

      {!editing && clients.length > 0 && (
        <section className="card">
          <table className="table">
            <thead><tr><th className="label">Client</th><th className="label">Included</th><th className="label">Not included</th><th className="label">Revisions</th><th className="label">Extras caught</th></tr></thead>
            <tbody>
              {paged.items.map((c) => {
                const s = stats[c.client_id] || {}
                const included = lines(c.deliverables), excluded = lines(c.exclusions)
                const total = c.revisions_included || 0, used = c.revisions_used || 0
                return (
                  <tr key={c.client_id} className="clickable" tabIndex={0} onClick={() => setEditing(c)} onKeyDown={(e) => e.key === 'Enter' && setEditing(c)}>
                    <td><div className="client-cell"><Avatar name={c.name} square/><div><strong>{c.name}</strong><span>{titleCase(c.pricing_model)}{c.project_fee ? ` · ${money(c.project_fee)}` : ''}{c.hourly_rate ? ` · ${money(c.hourly_rate)}/h` : ''}</span></div></div></td>
                    <td><ul className="scope-list">{included.slice(0, 3).map((d) => <li key={d}>{d}</li>)}{included.length > 3 && <li className="none">+{included.length - 3} more</li>}{!included.length && <li className="none">Nothing recorded</li>}</ul></td>
                    <td><ul className="scope-list excl">{excluded.slice(0, 3).map((d) => <li key={d}>{d}</li>)}{!excluded.length && <li className="none">—</li>}</ul></td>
                    <td><span className="mono">{used}/{total}</span>{total > 0 && <div className={`meter ${used >= total ? 'full' : ''}`}>{Array.from({ length: Math.min(total, 8) }, (_, i) => <i key={i} className={i < used ? 'used' : ''}/>)}</div>}</td>
                    <td><div className={`amount ${s.extras_amount ? 'billable' : ''}`}>{money(s.extras_amount)}</div><div className="muted" style={{ fontSize: 12 }}>{plural(s.extras_count || 0, 'request')}</div></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <Pagination {...paged} noun="clients"/>
        </section>
      )}
    </>
  )
}

const planName = (id) => PLANS.find((p) => p.id === id)?.name || 'Free'

function UsageBar({ label, used, limit }) {
  const unlimited = limit === null || limit === undefined
  const pct = unlimited ? 8 : Math.min(100, Math.round((used / Math.max(1, limit)) * 100))
  return (
    <div className={`usage ${!unlimited && pct >= 90 ? 'hot' : ''}`}>
      <div className="usage-top"><span>{label}</span><b className="mono">{used.toLocaleString()}{unlimited ? '' : ` / ${limit.toLocaleString()}`}</b></div>
      <div className="usage-bar"><i style={{ width: `${pct}%` }}/></div>
      {unlimited && <small>Unlimited</small>}
    </div>
  )
}
const longDate = (iso) => iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' }) : ''

const INVOICE_STATUS = { draft: 'Draft', sent: 'Sent', paid: 'Paid', void: 'Void' }

function InvoiceView({ invoice, from, clientEmails, onClose }) {
  const print = () => { document.body.classList.add('printing'); window.print(); setTimeout(() => document.body.classList.remove('printing'), 500) }
  return (
    <div className="invoice-overlay" onClick={onClose}>
      <div className="invoice-wrap" onClick={(e) => e.stopPropagation()}>
        <div className="invoice-tools">
          <button className="btn primary" onClick={print}><Icon name="copy" size={14}/>Print / Save as PDF</button>
          <button className="btn quiet" onClick={onClose}>Close</button>
        </div>
        <article className="invoice-print">
          <header>
            <div><h2>Invoice</h2><span className="mono">{invoice.number}</span></div>
            <span className={`inv-status s-${invoice.status}`}>{INVOICE_STATUS[invoice.status]}</span>
          </header>
          <div className="invoice-parties">
            <div><span className="label">From</span><strong>{from?.name}</strong><span>{from?.email}</span></div>
            <div><span className="label">Bill to</span><strong>{invoice.client_name}</strong><span>{clientEmails}</span></div>
            <div><span className="label">Issued</span><strong>{longDate(invoice.created_at)}</strong><span className="label" style={{ marginTop: 8 }}>Due</span><strong>{longDate(invoice.due_date)}</strong></div>
          </div>
          <table>
            <thead><tr><th>Description</th><th>Hours</th><th>Rate</th><th>Amount</th></tr></thead>
            <tbody>
              {invoice.items.map((i) => (
                <tr key={i.entry_id}><td>{i.description}{i.date && <small>{shortDate(i.date)}</small>}</td><td>{i.hours ? i.hours : '—'}</td><td>{i.rate ? money(i.rate) : 'Fixed'}</td><td>{money(i.amount)}</td></tr>
              ))}
            </tbody>
            <tfoot><tr><td colSpan="3">Total due</td><td>{money(invoice.total_amount)}</td></tr></tfoot>
          </table>
          {invoice.notes && <p className="invoice-notes">{invoice.notes}</p>}
          <footer>Please pay within 14 days. Thank you for your business.</footer>
        </article>
      </div>
    </div>
  )
}

function InvoicesPage({ showToast }) {
  const { has, go } = usePlan()
  const [data, setData] = useState(null)
  const [sending, setSending] = useState('')
  const sendInvoice = async (inv) => {
    if (!has('invoice_email')) { showToast('Emailing invoices is included with Pro and Studio.', 'error'); go('billing'); return }
    const to = window.prompt(`Send ${inv.number} to which email? Leave as is to use the client's address on file.`, '')
    if (to === null) return
    setSending(inv.invoice_id)
    try { const r = await api.post(`/invoices/${inv.invoice_id}/send`, { to: to.trim() || null }); showToast(`${inv.number} sent to ${r.to}.`); load() }
    catch (e) { showToast(e.message, 'error') } finally { setSending('') }
  }
  const [viewing, setViewing] = useState(null)
  const [busy, setBusy] = useState('')
  const load = useCallback(() => api.get('/invoices').then(setData).catch((e) => showToast(e.message, 'error')), [showToast])
  useEffect(() => { load() }, [load])

  const create = async (client) => {
    setBusy(client)
    try { const inv = await api.post('/invoices', { client_name: client }); showToast(`${inv.number} created for ${client}.`); await load(); setViewing(inv) }
    catch (e) { showToast(e.message, 'error') } finally { setBusy('') }
  }
  const status = async (inv, next) => {
    if (next === 'void' && !window.confirm(`Void ${inv.number}? Its work becomes available to invoice again.`)) return
    try { await api.post(`/invoices/${inv.invoice_id}/status`, { status: next }); showToast(`${inv.number} marked ${INVOICE_STATUS[next].toLowerCase()}.`); load() }
    catch (e) { showToast(e.message, 'error') }
  }
  const emailsFor = (name) => data?.unbilled.find((g) => g.client_name === name)?.contact_emails || ''

  return (
    <>
      <div className="page-title"><div><h1>Invoices</h1><p>Turn accepted change orders and logged hours into invoices.</p></div></div>
      {!data ? <div className="card"><div className="skel"><i style={{ width: '40%' }}/><i style={{ width: '70%' }}/></div></div> : <>
        <section className="kpis kpis-3">
          <div className="card kpi hero"><span className="kpi-top"><span className="label">Ready to invoice</span><Icon name="dollar"/></span><strong><CountUp value={data.summary.unbilled_total} format={money}/></strong><small>{plural(data.unbilled.length, 'client')}</small></div>
          <div className="card kpi"><span className="kpi-top"><span className="label">Outstanding</span><Icon name="mail"/></span><strong><CountUp value={data.summary.outstanding_total} format={money}/></strong><small>draft or sent, not paid yet</small></div>
          <div className="card kpi"><span className="kpi-top"><span className="label">Paid</span><Icon name="check"/></span><strong><CountUp value={data.summary.paid_total} format={money}/></strong><small>all time</small></div>
        </section>

        <section className="card">
          <div className="card-head"><div><h2>Ready to invoice</h2><p>Billable work that isn't on an invoice yet.</p></div></div>
          {data.unbilled.length === 0
            ? <div className="mini-empty">Nothing to invoice yet. Accept a change order in the Inbox, or log billable hours, and it appears here.</div>
            : data.unbilled.map((g) => (
              <div key={g.client_name} className="unbilled-row">
                <Avatar name={g.client_name} square/>
                <div className="unbilled-main">
                  <strong>{g.client_name}</strong>
                  <ul>{g.items.slice(0, 4).map((i) => <li key={i.entry_id}><span>{i.description}</span><b className="mono">{money(i.amount)}</b></li>)}{g.items.length > 4 && <li className="muted">+{g.items.length - 4} more</li>}</ul>
                </div>
                <div className="unbilled-total"><span className="amount billable">{money(g.total)}</span>
                  <button className="btn primary sm" onClick={() => create(g.client_name)} disabled={!!busy}>{busy === g.client_name ? 'Creating…' : 'Create invoice'}</button>
                </div>
              </div>
            ))}
        </section>

        <section className="card">
          <div className="card-head"><div><h2>All invoices</h2><p>Mark them sent and paid as you go.</p></div></div>
          {data.invoices.length === 0
            ? <div className="mini-empty">No invoices yet.</div>
            : <table className="table">
                <thead><tr><th className="label">Invoice</th><th className="label">Client</th><th className="label">Due</th><th className="label">Status</th><th className="label">Amount</th></tr></thead>
                <tbody>
                  {data.invoices.map((inv) => (
                    <tr key={inv.invoice_id} className={inv.status === 'void' ? 'muted-row' : ''}>
                      <td><button className="link-btn mono" onClick={() => setViewing(inv)}>{inv.number}</button><div className="muted" style={{ fontSize: 12 }}>{shortDate(inv.created_at)}</div></td>
                      <td>{inv.client_name}</td>
                      <td>{inv.status === 'paid' ? <span className="muted">Paid {shortDate(inv.paid_at)}</span> : shortDate(inv.due_date)}</td>
                      <td><span className={`inv-status s-${inv.status}`}>{INVOICE_STATUS[inv.status]}</span></td>
                      <td>
                        <div className="amount">{money(inv.total_amount)}</div>
                        <div className="inv-actions">
                          <button className="btn sm quiet" onClick={() => setViewing(inv)}>View</button>
                          {(inv.status === 'draft' || inv.status === 'sent') && <button className="btn sm" onClick={() => sendInvoice(inv)} disabled={sending === inv.invoice_id}>{!has('invoice_email') && <span className="lock-badge">🔒</span>}<Icon name="mail" size={14}/>{sending === inv.invoice_id ? 'Sending…' : 'Email to client'}</button>}
                          {inv.status === 'draft' && <button className="btn sm quiet" onClick={() => status(inv, 'sent')}>Mark sent</button>}
                          {(inv.status === 'draft' || inv.status === 'sent') && <button className="btn sm money" onClick={() => status(inv, 'paid')}>Mark paid</button>}
                          {inv.status !== 'void' && inv.status !== 'paid' && <button className="btn sm danger" onClick={() => status(inv, 'void')}>Void</button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>}
        </section>
      </>}
      {viewing && <InvoiceView invoice={viewing} from={data?.from} clientEmails={emailsFor(viewing.client_name)} onClose={() => setViewing(null)}/>}
    </>
  )
}

function BillingPage({ summary, billing, showToast }) {
  const [busy, setBusy] = useState('')
  const recovered = summary?.extras_amount || 0
  const current = billing?.plan

  const goTo = async (path, body, label) => {
    setBusy(label)
    try {
      const { url } = await api.post(path, body)
      window.location.assign(url)
    } catch (e) { showToast(e.message, 'error'); setBusy('') }
  }

  const statusLine = !billing ? 'Loading your plan…'
    : current
      ? billing.cancel_at_period_end
        ? `${planName(current)} plan · cancelled, ends ${longDate(billing.current_period_end)}`
        : billing.status === 'past_due'
          ? `${planName(current)} plan · payment failed, please update your card`
          : `${planName(current)} plan · renews ${longDate(billing.current_period_end)}`
      : billing.entitlements?.tier === 'trial'
        ? `Free Pro trial · ${plural(billing.entitlements.trial_days_left, 'day')} left. Choose a plan to keep going after ${longDate(billing.entitlements.trial_ends_at)}.`
        : billing.entitlements?.tier === 'none'
          ? 'Your free trial has ended. Choose a plan to keep checking client email.'
          : `${CURRENT_PLAN.name}. ${CURRENT_PLAN.note}`
  const ent = billing?.entitlements

  return (
    <>
      <div className="page-title">
        <div>
          <h1>Plan & billing {billing?.test_mode && <span className="test-badge" title="Stripe test mode: use card 4242 4242 4242 4242. No real money moves.">Test mode</span>}</h1>
          <p>{statusLine}</p>
        </div>
        {billing?.has_customer && <button className="btn" onClick={() => goTo('/billing/portal', {}, 'portal')} disabled={!!busy}><Icon name="card"/>{busy === 'portal' ? 'Opening…' : 'Manage billing'}</button>}
      </div>
      {ent?.tier === 'none' && <section className="card notice-bad">Your free trial has ended. Your clients and results are safe. Pick a plan below to keep checking email and adding clients.</section>}
      {ent && (
        <section className="card usage-card">
          <div className="card-head"><div><h2>This month</h2><p>{ent.label}{ent.limits.auto_checks ? ' · automatic checks every 15 minutes' : ' · checks when you click “Check inbox”'}</p></div></div>
          <div className="card-body usage-grid">
            <UsageBar label="Client emails checked" used={ent.usage.emails_this_month} limit={ent.limits.emails_per_month}/>
            <UsageBar label="Clients" used={ent.usage.clients} limit={ent.limits.clients}/>
          </div>
        </section>
      )}
      {billing?.status === 'past_due' && <section className="card notice-bad">Your last payment didn’t go through. Stripe will retry. Update your card in <b>Manage billing</b> to keep your plan.</section>}
      {recovered > 0 && (
        <section className="card roi">
          <span className="roi-num">{money(recovered)}</span>
          <p>in billable extras caught so far. That's {Math.max(1, Math.floor(recovered / PLANS[1].price))}× the monthly cost of Pro.</p>
        </section>
      )}
      <div className="plans">
        {PLANS.map((p) => {
          const isCurrent = current === p.id
          const available = billing?.enabled && billing.plans_available?.includes(p.id)
          return (
            <section key={p.id} className={`card plan ${p.featured ? 'featured' : ''} ${isCurrent ? 'current' : ''}`}>
              {isCurrent ? <span className="ribbon current">Your plan</span> : p.featured && <span className="ribbon">Most popular</span>}
              <h3>{p.name}</h3>
              <div className="price"><strong>${p.price}</strong><span>/ month</span></div>
              <p>{p.blurb}</p>
              {isCurrent
                ? <button className="btn block" onClick={() => goTo('/billing/portal', {}, 'portal')} disabled={!!busy}>Manage plan</button>
                : current
                  ? <button className="btn block" onClick={() => goTo('/billing/portal', {}, 'portal')} disabled={!!busy}>Switch to {p.name}</button>
                  : available
                    ? <button className={`btn block ${p.featured ? 'money' : ''}`} onClick={() => goTo('/billing/checkout', { plan: p.id }, p.id)} disabled={!!busy}>{busy === p.id ? 'Opening checkout…' : `Upgrade to ${p.name}`}</button>
                    : <button className="btn block" disabled title="Payments aren't set up on the server yet">Checkout coming soon</button>}
              <ul>{p.features.map((f) => <li key={f}><Icon name="check" size={14}/>{f}</li>)}</ul>
            </section>
          )
        })}
      </div>
      <p className="muted billing-fine">Payments are handled by Stripe. Skopli never sees your card details. Cancel any time from Manage billing.</p>
    </>
  )
}

function MailboxCard({ emailStatus, setEmailStatus, showToast }) {
  const [editing, setEditing] = useState(false)
  const [address, setAddress] = useState('')
  const [password, setPassword] = useState('')
  const [server, setServer] = useState('imap.gmail.com')
  const [busy, setBusy] = useState('')
  const connected = !!emailStatus?.configured
  const open = !connected || editing

  useEffect(() => {
    setAddress(emailStatus?.address || emailStatus?.suggested_address || '')
    setServer(emailStatus?.server || 'imap.gmail.com')
  }, [emailStatus])

  const connect = async (e) => {
    e.preventDefault()
    setBusy('connect')
    try {
      await api.post('/email/connect', { email_address: address, app_password: password, imap_server: server })
      setPassword(''); setEditing(false)
      setEmailStatus(await api.get('/email/status'))
      showToast('Inbox connected. Skopli will check it from now on.')
    } catch (err) { showToast(err.message, 'error') } finally { setBusy('') }
  }
  const verify = async () => {
    setBusy('verify')
    try { await api.post('/email/verify'); showToast('Inbox connection works.') }
    catch (err) { showToast(err.message, 'error') } finally { setBusy('') }
  }
  const disconnect = async () => {
    if (!window.confirm('Disconnect this inbox? Skopli will stop checking it. Your clients and past results stay.')) return
    setBusy('disconnect')
    try { await api.post('/email/disconnect'); setEmailStatus(await api.get('/email/status')); showToast('Inbox disconnected.') }
    catch (err) { showToast(err.message, 'error') } finally { setBusy('') }
  }

  return (
    <section className="card">
      <div className="card-head"><div><h2>Your inbox</h2><p>Skopli reads client email here and saves drafts. It never sends on its own.</p></div></div>
      <div className="card-body stack">
        <div className="status-line">
          <span className={`dot ${connected ? 'on' : ''}`}/>
          <div><b>{connected ? 'Inbox connected' : 'No inbox connected'}</b><small>{connected ? emailStatus.address : 'Connect it below to start checking client email.'}</small></div>
        </div>

        {open ? (
          <form className="stack" onSubmit={connect}>
            <label className="field"><span>Email address <small>· usually the one you signed in with</small></span>
              <input type="email" value={address} onChange={(e) => setAddress(e.target.value)} required autoComplete="email"/></label>
            <label className="field"><span>App password <small>· 16 characters from Google, not your normal password</small></span>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required placeholder="xxxx xxxx xxxx xxxx" autoComplete="off"/></label>
            <details className="mailbox-help">
              <summary>How do I get an app password?</summary>
              <ol>
                <li>Turn on 2-Step Verification for your Google account, if it isn't already.</li>
                <li>Open <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">myaccount.google.com/apppasswords</a>.</li>
                <li>Create one called “Skopli” and paste the 16 characters here.</li>
              </ol>
              <p>You can revoke it there any time. Skopli stores it encrypted and only uses it to read client email and save drafts.</p>
            </details>
            <details className="mailbox-help">
              <summary>Not using Gmail?</summary>
              <label className="field" style={{ marginTop: 10 }}><span>IMAP server</span>
                <input value={server} onChange={(e) => setServer(e.target.value)} placeholder="imap.gmail.com"/></label>
            </details>
            <div className="actions">
              <button className="btn primary" type="submit" disabled={!!busy}>{busy === 'connect' ? 'Checking the inbox…' : connected ? 'Save' : 'Connect inbox'}</button>
              {connected && <button className="btn quiet" type="button" onClick={() => setEditing(false)}>Cancel</button>}
            </div>
          </form>
        ) : (
          <div className="actions">
            <button className="btn" onClick={verify} disabled={!!busy}>{busy === 'verify' ? 'Checking…' : 'Test connection'}</button>
            <button className="btn quiet" onClick={() => setEditing(true)}>Change</button>
            <button className="btn danger" onClick={disconnect} disabled={!!busy}>Disconnect</button>
          </div>
        )}
      </div>
    </section>
  )
}

function DigestCard({ billing, setBilling, showToast }) {
  const ent = billing?.entitlements
  const [busy, setBusy] = useState('')
  if (!ent) return null
  const toggle = async () => {
    setBusy('toggle')
    try { const next = await api.post('/settings/weekly-digest', { enabled: !ent.weekly_digest_setting }); setBilling((b) => ({ ...b, entitlements: next })); showToast(next.weekly_digest ? 'Weekly summary is on.' : 'Weekly summary is off.') }
    catch (e) { showToast(e.message, 'error') } finally { setBusy('') }
  }
  const sendNow = async () => {
    setBusy('send')
    try { const r = await api.post('/digest/send-now', {}); showToast(`Sent to ${r.to}. Check your inbox (and spam).`) }
    catch (e) { showToast(e.message, 'error') } finally { setBusy('') }
  }
  if (!ent.features.includes('weekly_digest')) {
    return (
      <section className="card">
        <div className="card-head"><div><h2>Weekly summary</h2><p>Every Monday: extra work caught, money recovered, and what's waiting on you.</p></div></div>
        <div className="card-body"><LockedNote feature="weekly_digest">The weekly summary email is included with Pro and Studio.</LockedNote></div>
      </section>
    )
  }
  return (
    <section className="card">
      <div className="card-head"><div><h2>Weekly summary</h2><p>Every Monday: extra work caught, money recovered, and what's waiting on you.</p></div></div>
      <div className="card-body stack">
        <label className="switch-row">
          <span><b>{ent.weekly_digest ? 'On' : 'Off'}</b><small>{ent.last_digest_at ? `Last sent ${new Date(ent.last_digest_at).toLocaleDateString()}` : 'Sent by email to the address you signed in with.'}</small></span>
          <button type="button" role="switch" aria-checked={ent.weekly_digest} className={`switch ${ent.weekly_digest ? 'on' : ''}`} onClick={toggle} disabled={!!busy}><i/></button>
        </label>
        <div className="actions"><button className="btn" onClick={sendNow} disabled={!!busy}><Icon name="mail" size={14}/>{busy === 'send' ? 'Sending…' : 'Send me one now'}</button></div>
      </div>
    </section>
  )
}

function AutoCheckCard({ billing, setBilling, showToast, go }) {
  const ent = billing?.entitlements
  const [busy, setBusy] = useState(false)
  if (!ent) return null
  const included = ent.limits.auto_checks
  const toggle = async () => {
    setBusy(true)
    try {
      const next = await api.post('/settings/auto-check', { enabled: !ent.auto_check_setting })
      setBilling((b) => ({ ...b, entitlements: next }))
      showToast(next.auto_check_setting ? 'Automatic checks are on.' : 'Automatic checks are off.')
    } catch (e) { showToast(e.message, 'error') } finally { setBusy(false) }
  }
  return (
    <section className="card">
      <div className="card-head"><div><h2>Automatic checks</h2><p>Skopli checks your inbox every 15 minutes, so new requests are waiting for you.</p></div></div>
      <div className="card-body stack">
        {included ? (
          <>
            <label className="switch-row">
              <span><b>{ent.auto_check_setting ? 'On' : 'Off'}</b><small>{ent.last_auto_check ? `Last automatic check ${new Date(ent.last_auto_check).toLocaleString()}` : 'Runs once your inbox is connected and you have a client.'}</small></span>
              <button type="button" role="switch" aria-checked={ent.auto_check_setting} className={`switch ${ent.auto_check_setting ? 'on' : ''}`} onClick={toggle} disabled={busy}><i/></button>
            </label>
          </>
        ) : (
          <>
            <p>Included with Pro and Studio. On {ent.label}, Skopli checks when you click “Check inbox”.</p>
            <div className="actions"><button className="btn" onClick={() => go('billing')}>See plans</button></div>
          </>
        )}
      </div>
    </section>
  )
}

function SettingsPage({ emailStatus, setEmailStatus, showToast, onCleared, theme, setTheme, billing, setBilling, go }) {
  const [checking, setChecking] = useState(false)
  const verify = async () => {
    setChecking(true)
    try { await api.post('/email/verify'); showToast('Mailbox verified.') }
    catch (error) { showToast(error.message || 'Could not verify mailbox.', 'error') }
    finally { setChecking(false) }
  }
  const clear = async () => {
    if (!window.confirm('Clear all processed emails, drafts and decisions? Client agreements are kept.')) return
    try { await api.post('/data/clear'); showToast('Processed data cleared.'); onCleared() }
    catch (e) { showToast(e.message, 'error') }
  }
  return (
    <>
      <div className="page-title"><div><h1>Settings</h1><p>Your inbox connection, appearance and data.</p></div></div>
      <div className="grid-2">
        <div className="stack">
          <MailboxCard emailStatus={emailStatus} setEmailStatus={setEmailStatus} showToast={showToast}/>
          <AutoCheckCard billing={billing} setBilling={setBilling} showToast={showToast} go={go}/>
          <DigestCard billing={billing} setBilling={setBilling} showToast={showToast}/>
        </div>
        <div className="stack">
          <section className="card">
            <div className="card-head"><div><h2>Appearance</h2><p>Follow your system, or pick one.</p></div></div>
            <div className="card-body">
              <div className="segmented" role="radiogroup" aria-label="Theme">
                {[['', 'System'], ['light', 'Light'], ['dark', 'Dark']].map(([value, label]) => (
                  <button key={label} role="radio" aria-checked={theme === value} className={theme === value ? 'active' : ''} onClick={() => setTheme(value)}>{label}</button>
                ))}
              </div>
            </div>
          </section>
          <section className="card">
            <div className="card-head"><div><h2>Processed data</h2><p>Remove processed emails, drafts and decisions. Clients stay.</p></div></div>
            <div className="card-body"><button className="btn danger" onClick={clear}>Clear processed data</button></div>
          </section>
        </div>
      </div>
    </>
  )
}

/* ─── Live progress of a running check ─── */

const STAGES = [
  { id: 'connecting', label: 'Connect' },
  { id: 'reading', label: 'Read inbox' },
  { id: 'checking', label: 'Check emails' },
  { id: 'saving', label: 'Save drafts' },
]

function CycleProgress({ progress }) {
  const stage = progress.stage
  const finished = stage === 'done' || stage === 'error'
  const stageIndex = finished ? STAGES.length : Math.max(0, STAGES.findIndex((s) => s.id === stage))
  const total = progress.total || 0, done = progress.done || 0
  // Overall bar: first two stages are quick, checking emails is most of the work.
  const pct = finished ? 100 : stage === 'checking' && total ? 25 + (done / total) * 65 : stage === 'saving' ? 92 : stageIndex * 12 + 5
  const skipped = (progress.skipped?.not_clients || 0) + (progress.skipped?.newsletters || 0)
  return (
    <section className={`card progress-card ${finished ? 'finished' : ''} ${stage === 'error' ? 'failed' : ''}`} role="status" aria-live="polite">
      <div className="progress-top">
        <span className={finished ? '' : 'spin'} style={{ display: 'grid' }}><Icon name={stage === 'done' ? 'check' : stage === 'error' ? 'alert' : 'refresh'}/></span>
        <div className="progress-text">
          <strong>{stage === 'done' ? 'Inbox checked' : stage === 'error' ? 'Check failed' : progress.message || 'Checking your inbox'}</strong>
          <span>
            {stage === 'reading' && progress.to_read > 0 && `${progress.read || 0} of ${plural(progress.to_read, 'new email')} read · only mail since your last check`}
            {stage === 'checking' && total > 0 && `${done} of ${plural(total, 'client email')} checked`}
            {stage === 'checking' && total > 0 && progress.current && ` · now: ${progress.current}`}
            {skipped > 0 && ` · skipped ${skipped} from non-clients`}
            {stage === 'error' && progress.message}
          </span>
        </div>
        {total > 0 && <span className="progress-count mono">{done}/{total}</span>}
      </div>
      <div className="progress"><i style={{ width: `${pct}%` }}/></div>
      <ol className="progress-stages">
        {STAGES.map((s, i) => <li key={s.id} className={i < stageIndex ? 'done' : i === stageIndex ? 'active' : ''}>{s.label}</li>)}
      </ol>
    </section>
  )
}

/* ─── Shell ─── */

function AccountMenu({ user, go, signOut }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    const close = (e) => { if (!ref.current?.contains(e.target)) setOpen(false) }
    const esc = (e) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open])
  return (
    <div className="account" ref={ref}>
      {open && (
        <div className="menu" role="menu">
          <button role="menuitem" onClick={() => { setOpen(false); go('settings') }}><Icon name="settings"/>Settings</button>
          <button role="menuitem" onClick={() => { setOpen(false); go('billing') }}><Icon name="card"/>Plan & billing</button>
          <hr/>
          <button role="menuitem" onClick={signOut}><Icon name="logout"/>Sign out</button>
        </div>
      )}
      <button className="account-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Avatar name={user.name || user.email}/>
        <div><strong>{user.name || 'Your account'}</strong><span>{user.email}</span></div>
      </button>
    </div>
  )
}

const PAGE_LABEL = { overview: 'Overview', inbox: 'Inbox', clients: 'Clients', invoices: 'Invoices', billing: 'Plan & billing', settings: 'Settings' }

export default function App() {
  // Who is signed in. Not signed in (401) goes to the login page.
  const [currentUser, setCurrentUser] = useState(null)
  const [authProblem, setAuthProblem] = useState('')
  useEffect(() => {
    api.get('/auth/me').then(setCurrentUser).catch((e) => {
      if (e.status === 401) window.location.replace('/login')
      else setAuthProblem(e.message === 'Failed to fetch' ? 'Cannot reach the Skopli server. Is the backend running?' : e.message)
    })
  }, [])
  const [view, setViewState] = useState(() => {
    const hash = window.location.hash.slice(1)
    return VIEWS.includes(hash) ? hash : 'overview'
  })
  const [filter, setFilter] = useState('all')
  const [requests, setRequests] = useState([])
  const [escalations, setEscalations] = useState([])
  const [drafts, setDrafts] = useState([])
  const [clients, setClients] = useState([])
  const [summary, setSummary] = useState(null)
  const [billing, setBilling] = useState(null)
  const [emailStatus, setEmailStatus] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState(null)
  const [navOpen, setNavOpen] = useState(false)
  const [toast, setToast] = useState(null)
  const [theme, setThemeState] = useState(readTheme)

  useEffect(() => {
    if (theme) document.documentElement.dataset.theme = theme
    else delete document.documentElement.dataset.theme
  }, [theme])
  const setTheme = (t) => { setThemeState(t); writeTheme(t) }

  const go = useCallback((id, nextFilter) => {
    setViewState(id); setNavOpen(false)
    if (nextFilter) setFilter(nextFilter)
    if (window.location.hash.slice(1) !== id) window.history.pushState(null, '', `#${id}`)
  }, [])
  useEffect(() => {
    const onPop = () => { const hash = window.location.hash.slice(1); setViewState(VIEWS.includes(hash) ? hash : 'overview') }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const showToast = useCallback((message, type = 'success') => { setToast({ message, type }); setTimeout(() => setToast(null), 4000) }, [])
  const refreshData = useCallback(async () => {
    try {
      const [reqs, escs, drts, cls, sum] = await Promise.all([api.get('/requests'), api.get('/escalations'), api.get('/drafts'), api.get('/clients'), api.get('/scope/summary')])
      setRequests([...reqs].reverse()); setEscalations(escs); setDrafts(drts); setClients(cls); setSummary(sum)
      api.get('/billing/status').then(setBilling).catch(() => {})
    } catch (e) {
      showToast(e.message === 'Failed to fetch' ? 'Cannot reach the Skopli server. Is the backend running?' : e.message, 'error')
    } finally { setLoading(false) }
  }, [showToast])
  useEffect(() => {
    if (!currentUser) return
    refreshData()
    api.get('/email/status').then(setEmailStatus).catch(() => setEmailStatus({ configured: false }))
    // Back from Stripe Checkout: confirm with Stripe right away (the webhook may still be on its way).
    const params = new URLSearchParams(window.location.search)
    const outcome = params.get('checkout'), sessionId = params.get('session_id')
    if (outcome) window.history.replaceState(null, '', window.location.pathname + window.location.hash)
    const loadBilling = outcome === 'success' && sessionId
      ? api.post(`/billing/confirm?session_id=${encodeURIComponent(sessionId)}`).then((b) => { showToast(`Welcome to ${planName(b.plan)}! Your plan is active.`); return b })
      : api.get('/billing/status')
    loadBilling.then(setBilling).catch(() => setBilling({ enabled: false }))
    if (outcome === 'cancelled') showToast('Checkout cancelled. You haven’t been charged.')
  }, [currentUser, refreshData])

  const escalationFor = useCallback((id) => escalations.find((e) => e.related_request_id === id), [escalations])
  const lists = useMemo(() => ({
    all: requests,
    attention: requests.filter((r) => escalationFor(r.request_id)),
    extras: requests.filter((r) => r.scope_verdict === 'out_of_scope'),
    drafts: requests.filter((r) => drafts.some((d) => d.request_id === r.request_id)),
  }), [requests, drafts, escalationFor])
  const visible = useMemo(() => {
    const q = search.toLowerCase()
    return lists[filter].filter((r) => `${r.client_name} ${r.summary} ${r.type} ${r.body || ''}`.toLowerCase().includes(q))
  }, [lists, filter, search])
  const selected = visible.find((r) => r.request_id === selectedId) || visible[0] || null

  // Keyboard shortcuts: / search · j/k next/previous email · ←/→ detail pages · ? help · Esc close
  const searchRef = useRef(null)
  const [showKeys, setShowKeys] = useState(false)
  useEffect(() => {
    const onKey = (e) => {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable
      if (e.key === 'Escape') { setShowKeys(false); if (typing) e.target.blur(); return }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === '?') { e.preventDefault(); setShowKeys((v) => !v) }
      else if (e.key === '/') { e.preventDefault(); searchRef.current?.focus() }
      else if ((e.key === 'j' || e.key === 'k') && view === 'inbox' && visible.length) {
        const at = Math.max(0, visible.findIndex((r) => r.request_id === selected?.request_id))
        const next = visible[Math.min(visible.length - 1, Math.max(0, at + (e.key === 'j' ? 1 : -1)))]
        setSelectedId(next.request_id)
        requestAnimationFrame(() => document.querySelector(`.row[data-id="${next.request_id}"]`)?.scrollIntoView({ block: 'nearest', behavior: prefersReducedMotion() ? 'auto' : 'smooth' }))
      } else if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && view === 'inbox' && !e.target.closest?.('.casefile')) {
        const caseFile = document.querySelector('.casefile.paged')
        caseFile?.dispatchEvent(new KeyboardEvent('keydown', { key: e.key, bubbles: true }))
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [view, visible, selected])

  const openEmail = (id, nextFilter) => { setSelectedId(id); go('inbox', nextFilter) }
  const summarize = useCallback((result) => {
    const n = result?.actions_taken?.length || 0
    const extras = result?.actions_taken?.filter((a) => a.scope_verdict === 'out_of_scope').length || 0
    const skipped = (result?.skipped?.not_clients || 0) + (result?.skipped?.newsletters || 0)
    const skippedNote = (skipped ? ` Skipped ${skipped} from non-clients.` : '') + (result?.skipped?.deferred ? ` ${result.skipped.deferred} more will be checked next time.` : '')
    return n ? `Checked ${plural(n, 'client email')}${extras ? ` · caught ${plural(extras, 'billable extra')}` : ''}.${skippedNote}` : `No new client email.${skippedNote}`
  }, [])

  // Follow a running check until it finishes, updating the progress panel as it goes.
  const watchCycle = useCallback(async () => {
    setRunning(true)
    try {
      for (;;) {
        const status = await api.get('/cycles/status').catch(() => null)
        if (status) setProgress(status)
        if (!status || !status.running) {
          if (status?.stage === 'error') showToast(status.message || 'The check failed.', 'error')
          else if (status?.stage === 'done' && status.result?.skipped?.needs_mailbox) { showToast('Connect your inbox in Settings first.', 'error'); go('settings') }
          else if (status?.stage === 'done') showToast(summarize(status.result))
          break
        }
        await new Promise((done) => setTimeout(done, 1000))
      }
      await refreshData()
    } finally {
      setRunning(false)
      setTimeout(() => setProgress(null), 2500)
    }
  }, [refreshData, showToast, summarize])

  const runCycle = async () => {
    if (running) return
    try {
      await api.post('/cycles/run')
    } catch (e) {
      if (e.status === 402) { showToast(e.message, 'error'); go('billing'); return }
      if (e.status !== 409) { showToast(e.message || 'Could not check the inbox.', 'error'); return }
      // Already running (another tab or an earlier click): just follow that check.
    }
    watchCycle()
  }

  // Reloading the page mid-check picks the progress back up.
  useEffect(() => {
    if (!currentUser) return
    api.get('/cycles/status').then((s) => { if (s.running) watchCycle() }).catch(() => {})
  }, [currentUser, watchCycle])

  const resolve = async (id, body) => {
    try { await api.post(`/escalations/${id}/resolve`, body); showToast(body.decision === 'billable' ? 'Recorded as a billable extra.' : 'Decision recorded.'); await refreshData() }
    catch (e) { showToast(e.message, 'error') }
  }
  const extraOutcome = async (id, kind) => {
    try {
      const r = await api.post(`/requests/${id}/${kind}`, {})
      showToast(kind === 'accept' ? `Change order added to ${r.client?.name || 'the agreement'}. Nice work.` : 'Marked as declined.')
      await refreshData()
    } catch (e) { showToast(e.message, 'error') }
  }
  const saveDraft = async (id, body) => {
    try { await api.post(`/drafts/${id}`, { body }); showToast('Reply saved.'); await refreshData(); return true }
    catch (e) { showToast(e.message, 'error'); return false }
  }
  const draftToGmail = async (id) => {
    try { const r = await api.post(`/drafts/${id}/gmail`, {}); showToast(`Saved to Drafts in ${r.address}.`) }
    catch (e) { showToast(e.message, 'error') }
  }
  const price = async (id, body) => {
    try { await api.post(`/requests/${id}/price`, body); showToast('Price saved.'); await refreshData() }
    catch (e) { showToast(e.message, 'error') }
  }
  const signOut = async () => {
    await api.post('/auth/logout').catch(() => {})
    try { localStorage.removeItem('skopli_user') } catch { /* ignore */ }
    window.location.href = '/login'
  }
  if (!currentUser) {
    return (
      <div className="boot">
        <span className="brand-mark">s</span>
        {authProblem ? <><p>{authProblem}</p><button className="btn" onClick={() => window.location.reload()}>Try again</button></> : <p className="muted">Loading your workspace…</p>}
      </div>
    )
  }

  const counts = { inbox: lists.attention.length }
  const navButton = (item) => (
    <button key={item.id} className={`nav-item ${view === item.id ? 'active' : ''}`} aria-current={view === item.id ? 'page' : undefined} onClick={() => go(item.id)}>
      <Icon name={item.icon}/>{item.label}{counts[item.id] > 0 && <span className="count hot">{counts[item.id]}</span>}
    </button>
  )

  return (
    <div className={`shell ${navOpen ? 'nav-open' : ''}`}>
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark">s</span><span className="wordmark"><i>skopli</i><b>.</b></span></div>
        <nav aria-label="Main">{NAV.map(navButton)}</nav>
        <div className="nav-section label">Account</div>
        <nav aria-label="Account">{NAV_ACCOUNT.map(navButton)}</nav>
        <div className="sidebar-foot">
          <div className="plan-card">
            <span className="label">{billing?.plan ? `${planName(billing.plan)} plan` : billing?.entitlements?.tier === 'trial' ? `Pro trial · ${plural(billing.entitlements.trial_days_left, 'day')} left` : billing?.entitlements?.tier === 'none' ? 'Trial ended' : CURRENT_PLAN.name}</span>
            <strong><em><CountUp value={summary?.extras_amount} format={money}/></em> recovered</strong>
            <p>{billing?.plan ? (!billing.current_period_end ? 'Active' : billing.cancel_at_period_end ? `Ends ${longDate(billing.current_period_end)}` : `Renews ${longDate(billing.current_period_end)}`) : billing?.entitlements?.tier === 'none' ? 'Choose a plan to keep checking email.' : billing?.entitlements?.tier === 'trial' ? 'Everything in Pro, free.' : CURRENT_PLAN.note}</p>
            <button className="btn sm" onClick={() => go('billing')}>{billing?.plan ? 'Manage plan' : 'Choose a plan'}</button>
          </div>
          <AccountMenu user={currentUser} go={go} signOut={signOut}/>
        </div>
      </aside>
      <div className="scrim" onClick={() => setNavOpen(false)}/>

      <div className="main">
        <header className="topbar">
          <button className="icon-btn menu-toggle" aria-label="Open menu" onClick={() => setNavOpen(true)}><Icon name="menu"/></button>
          <div className="crumb"><span>Workspace</span>/<b>{PAGE_LABEL[view]}</b></div>
          <div className="topbar-right">
            <label className="search"><Icon name="search"/><input ref={searchRef} value={search} onChange={(e) => { setSearch(e.target.value); if (view !== 'inbox') go('inbox') }} placeholder="Search emails and clients" aria-label="Search emails"/></label>
            <button className="btn primary" onClick={runCycle} disabled={running} title="Check the inbox for new client email">
              <span className={running ? 'spin' : ''} style={{ display: 'grid' }}><Icon name={running ? 'refresh' : 'play'}/></span><span className="run-label">{running ? (progress?.total ? `Checking ${progress.done || 0} of ${progress.total}` : 'Reading inbox…') : 'Check inbox'}</span>
            </button>
          </div>
        </header>

        <PlanContext.Provider value={{ features: billing?.entitlements?.features || [], loaded: !!billing?.entitlements, go }}>
        <main className="content" key={view}>
          {progress && <CycleProgress progress={progress}/>}
          {view === 'overview' && <OverviewPage billing={billing} user={currentUser} requests={requests} lists={lists} summary={summary} clients={clients} emailStatus={emailStatus} escalationFor={escalationFor} openEmail={openEmail} go={go} runCycle={runCycle} running={running}/>}
          {view === 'inbox' && <InboxPage filter={filter} setFilter={setFilter} lists={lists} visible={visible} loading={loading} selected={selected} setSelectedId={setSelectedId} escalationFor={escalationFor} drafts={drafts} onResolve={resolve} onPrice={price} onExtra={extraOutcome} onSaveDraft={saveDraft} onDraftToGmail={draftToGmail} showToast={showToast} runCycle={runCycle} running={running} search={search}/>}
          {view === 'clients' && <ClientsPage clients={clients} summary={summary} reload={refreshData} showToast={showToast} billing={billing} go={go}/>}
          {view === 'invoices' && <InvoicesPage showToast={showToast}/>}
          {view === 'billing' && <BillingPage summary={summary} billing={billing} showToast={showToast}/>}
          {view === 'settings' && <SettingsPage billing={billing} setBilling={setBilling} go={go} emailStatus={emailStatus} setEmailStatus={setEmailStatus} showToast={showToast} onCleared={refreshData} theme={theme} setTheme={setTheme}/>}
        </main>
        </PlanContext.Provider>
      </div>

      {showKeys && (
        <div className="keys-overlay" onClick={() => setShowKeys(false)}>
          <div className="card keys" role="dialog" aria-label="Keyboard shortcuts" onClick={(e) => e.stopPropagation()}>
            <div className="card-head"><h2>Keyboard shortcuts</h2><button className="btn sm quiet" onClick={() => setShowKeys(false)}>Close</button></div>
            <dl>
              {[['/', 'Search emails and clients'], ['j', 'Next email'], ['k', 'Previous email'], ['→', 'Next page of the email detail'], ['←', 'Previous page of the email detail'], ['?', 'Show or hide this list'], ['Esc', 'Close / leave a text field']].map(([k, d]) => (
                <div key={k}><dt><kbd>{k}</kbd></dt><dd>{d}</dd></div>
              ))}
            </dl>
          </div>
        </div>
      )}
      <button className="keys-hint" onClick={() => setShowKeys(true)} aria-label="Keyboard shortcuts">?</button>
      {toast && <div className={`toast ${toast.type}`} role="status" key={toast.message + toast.type}>{toast.message}<i className="toast-timer"/></div>}
    </div>
  )
}
