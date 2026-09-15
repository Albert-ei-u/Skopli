import { useCallback, useEffect, useMemo, useState } from 'react'
import AuthView from './AuthView'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

const api = {
  get: (path) => fetch(`${API}${path}`, { credentials: 'include' }).then(async (r) => {
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText)
    return r.json()
  }),
  post: (path, body = {}) => fetch(`${API}${path}`, {
    method: 'POST', credentials: 'include',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
  }).then(async (r) => {
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText)
    return r.json()
  }),
}

const navItems = [
  { id: 'inbox', label: 'Inbox', icon: '▤' },
  { id: 'attention', label: 'Needs attention', icon: '◈' },
  { id: 'drafts', label: 'Draft replies', icon: '✎' },
  { id: 'activity', label: 'Activity', icon: '◷' },
]

const formatDate = (value) => value ? new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : 'Today'
const titleCase = (value = '') => value.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase())

function StatusPill({ value }) {
  return <span className={`status-pill status-${value}`}>{titleCase(value)}</span>
}

function EmailRow({ email, selected, onSelect, onAsk }) {
  return (
    <div className={`email-row ${selected ? 'selected' : ''}`} onClick={() => onSelect(email)}>
      <div className="email-row-main">
        <div className="email-avatar">{(email.client_name || '?')[0].toUpperCase()}</div>
        <div className="email-row-copy">
          <div className="email-row-topline">
            <strong>{email.client_name || 'Unknown sender'}</strong>
            <span>{formatDate(email.created_at)}</span>
          </div>
          <div className="email-subject">{email.summary || 'No subject'}</div>
          <div className="email-row-meta"><StatusPill value={email.status || 'open'} /><span>{titleCase(email.type)}</span></div>
        </div>
      </div>
      <select className="row-menu" aria-label={`Actions for ${email.summary || 'email'}`} defaultValue="" onClick={(e) => e.stopPropagation()} onChange={(e) => { if (e.target.value === 'ask') onAsk(email); e.target.value = '' }}>
        <option value="">•••</option>
        <option value="ask">Ask about email</option>
        <option value="open">Open details</option>
      </select>
    </div>
  )
}

function DetailPanel({ email, escalation, onResolve, onAsk }) {
  const [question, setQuestion] = useState('')
  if (!email) return <div className="detail-empty"><div className="detail-empty-icon">✦</div><strong>Select an email</strong><span>Choose an email from the grouped inbox to inspect it.</span></div>

  const submitQuestion = (e) => {
    e.preventDefault()
    if (!question.trim()) return
    onAsk(question.trim(), email)
    setQuestion('')
  }

  return (
    <aside className="detail-panel">
      <div className="detail-header">
        <div><span className="eyebrow">Email detail</span><h2>{email.summary || 'No subject'}</h2></div>
        <StatusPill value={email.status || 'open'} />
      </div>
      <div className="detail-sender"><div className="email-avatar large">{(email.client_name || '?')[0].toUpperCase()}</div><div><strong>{email.client_name || 'Unknown sender'}</strong><span>Received {formatDate(email.created_at)}</span></div></div>
      <div className="detail-context"><span>Category</span><strong>{titleCase(email.type)}</strong><span>Request ID</span><code>{email.request_id?.slice(0, 12) || '—'}</code></div>
      {escalation && <div className={`attention-box ${escalation.urgency === 'urgent' ? 'urgent' : ''}`}><span className="eyebrow">Needs your decision</span><strong>{escalation.reason}</strong><p>{escalation.human_prompt}</p><div className="detail-actions"><button className="button primary" onClick={() => onResolve(escalation.flag_id, 'Approve as in-scope')}>Approve</button><button className="button secondary" onClick={() => onResolve(escalation.flag_id, 'Flag as billable extra')}>Flag as billable</button></div></div>}
      <div className="ask-card"><span className="eyebrow">Ask about this email</span><p>Use the email context to ask for a summary, risk check, or suggested reply.</p><form onSubmit={submitQuestion}><textarea value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="What should I know about this email?" rows="3"/><button className="button dark" type="submit">Ask Skopli <span>→</span></button></form></div>
    </aside>
  )
}

function SettingsView({ showToast }) {
  const [emailStatus, setEmailStatus] = useState(null)
  const [checking, setChecking] = useState(false)
  useEffect(() => { api.get('/email/status').then(setEmailStatus).catch(() => setEmailStatus({ configured: false })) }, [])
  const verify = async () => {
    setChecking(true)
    try { const result = await api.post('/email/verify'); setEmailStatus((current) => ({ ...current, configured: true, verified: result.verified })); showToast('Mailbox verified successfully.', 'success') }
    catch (error) { showToast(error.message || 'Could not verify mailbox.', 'error') }
    finally { setChecking(false) }
  }
  return <div className="settings-view"><div className="page-heading"><div><span className="eyebrow">Workspace</span><h1>Settings</h1><p>Manage how Skopli connects to your inbox and handles decisions.</p></div></div><div className="settings-grid"><section className="settings-card"><div className="settings-card-title"><div className="settings-icon">@</div><div><h3>Email connection</h3><p>Skopli reads unread messages and saves drafts through IMAP.</p></div></div><div className="settings-status"><span className={`status-dot ${emailStatus?.configured ? 'on' : ''}`}/><div><strong>{emailStatus?.configured ? 'Mailbox configured' : 'Mailbox not configured'}</strong><span>{emailStatus?.address || 'Add credentials in your deployment environment'}</span></div></div><div className="settings-note"><strong>How verification works</strong><p>Skopli uses your mailbox address and app password from the server environment. It opens a secure IMAP connection, checks the inbox, and never shows or stores the password in this app.</p></div><button className="button primary" onClick={verify} disabled={checking || !emailStatus?.configured}>{checking ? 'Verifying…' : 'Verify mailbox connection'}</button></section><section className="settings-card"><div className="settings-card-title"><div className="settings-icon">✦</div><div><h3>Agent preferences</h3><p>Choose how much autonomy Skopli has when processing email.</p></div></div><label className="setting-select-label">Default review level<select defaultValue="human"><option value="human">Ask me before ambiguous actions</option><option value="safe">Only ask for high-risk actions</option><option value="manual">Draft everything for review</option></select></label><label className="setting-select-label">Email grouping<select defaultValue="category"><option value="category">Group by category</option><option value="priority">Group by priority</option><option value="client">Group by client</option></select></label></section></div></div>
}

export default function App() {
  const [currentUser, setCurrentUser] = useState(() => { try { return JSON.parse(localStorage.getItem('skopli_user')) || null } catch { return null } })
  const [view, setView] = useState('inbox')
  const [requests, setRequests] = useState([])
  const [escalations, setEscalations] = useState([])
  const [drafts, setDrafts] = useState([])
  const [selected, setSelected] = useState(null)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [toast, setToast] = useState(null)

  const showToast = (message, type = 'success') => { setToast({ message, type }); setTimeout(() => setToast(null), 4000) }
  const refreshData = useCallback(async () => { try { const [reqs, escs, drts] = await Promise.all([api.get('/requests'), api.get('/escalations'), api.get('/drafts')]); setRequests(reqs); setEscalations(escs); setDrafts(drts); setSelected((current) => current ? reqs.find((item) => item.request_id === current.request_id) || current : reqs[0] || null) } catch { showToast('Your session may have expired. Please sign in again.', 'error') } finally { setLoading(false) } }, [])
  useEffect(() => { if (!currentUser) return; api.get('/auth/me').then(refreshData).catch(() => { localStorage.removeItem('skopli_user'); setCurrentUser(null); setLoading(false) }) }, [currentUser, refreshData])

  const grouped = useMemo(() => ({ attention: requests.filter((r) => escalations.some((e) => e.related_request_id === r.request_id)), open: requests.filter((r) => !escalations.some((e) => e.related_request_id === r.request_id) && r.status !== 'resolved'), completed: requests.filter((r) => r.status === 'resolved' || r.status === 'drafted') }), [requests, escalations])
  const visibleEmails = useMemo(() => { const source = view === 'attention' ? grouped.attention : view === 'drafts' ? requests.filter((r) => r.status === 'drafted') : view === 'activity' ? requests : requests; return source.filter((item) => `${item.client_name} ${item.summary} ${item.type}`.toLowerCase().includes(search.toLowerCase())) }, [view, requests, search, grouped])
  const selectedEscalation = selected && escalations.find((e) => e.related_request_id === selected.request_id)

  const runCycle = async () => { setRunning(true); try { const result = await api.post('/cycles/run'); showToast(`Cycle complete — ${result.actions_taken?.length || 0} emails processed.`); await refreshData() } catch (e) { showToast(e.message || 'Cycle failed.', 'error') } finally { setRunning(false) } }
  const resolve = async (id, decision) => { try { await api.post(`/escalations/${id}/resolve`, { decision }); setEscalations((items) => items.filter((item) => item.flag_id !== id)); showToast('Decision recorded.') } catch (e) { showToast(e.message, 'error') } }
  const ask = (question, email) => showToast(`Question captured for “${email.summary || 'this email'}”.`, 'success')
  const signOut = () => { api.post('/auth/logout').catch(() => {}); localStorage.removeItem('skopli_user'); setCurrentUser(null) }
  if (!currentUser) return <AuthView onLoginSuccess={(user) => { localStorage.setItem('skopli_user', JSON.stringify(user)); setCurrentUser(user) }} />

  return <div className="dashboard-shell"><aside className="sidebar"><div className="sidebar-brand"><img src="/favicon.svg" alt=""/><span>Sko<span>p</span>li</span></div><div className="workspace-switcher"><span className="workspace-label">WORKSPACE</span><select defaultValue="solo"><option value="solo">Solo consulting</option><option value="team">Team workspace</option></select></div><nav className="sidebar-nav">{navItems.map((item) => <button key={item.id} className={view === item.id ? 'active' : ''} onClick={() => setView(item.id)}><span>{item.icon}</span>{item.label}{item.id === 'attention' && grouped.attention.length > 0 && <b>{grouped.attention.length}</b>}</button>)}<div className="nav-divider"/><button className={view === 'settings' ? 'active' : ''} onClick={() => setView('settings')}><span>⚙</span>Settings</button></nav><div className="sidebar-bottom"><div className="plan-card"><span className="eyebrow">Agent status</span><strong>Ready to work</strong><span>Your inbox is private to you.</span></div><button className="signout-link" onClick={signOut}>Sign out</button></div></aside><main className="dashboard-main"><header className="dashboard-topbar"><div className="mobile-brand"><img src="/favicon.svg" alt=""/>Skopli</div><div className="topbar-search"><span>⌕</span><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search emails, clients, or topics"/></div><div className="topbar-actions"><button className="icon-button" title="Notifications">♢</button><select className="profile-menu" defaultValue="profile"><option value="profile">{currentUser.name || currentUser.email}</option><option value="settings" onClick={() => setView('settings')}>Settings</option><option value="signout">Sign out</option></select><button className="button primary run-button" onClick={runCycle} disabled={running}>{running ? 'Processing…' : 'Run cycle'} <span>↗</span></button></div></header>{view === 'settings' ? <SettingsView showToast={showToast}/> : <><div className="page-heading"><div><span className="eyebrow">{view === 'attention' ? 'Review queue' : 'Your inbox'}</span><h1>{view === 'attention' ? 'Needs your attention' : view === 'drafts' ? 'Draft replies' : view === 'activity' ? 'Activity' : 'Good morning, ' + (currentUser.name || 'there').split(' ')[0]}</h1><p>{view === 'inbox' ? 'Here is what Skopli found in your inbox today.' : 'Stay in control of every client conversation.'}</p></div><div className="heading-filter"><span>View</span><select value={view} onChange={(e) => setView(e.target.value)}><option value="inbox">All emails</option><option value="attention">Needs attention</option><option value="drafts">Draft replies</option><option value="activity">All activity</option></select></div></div><section className="stats-row"><div className="stat-card"><span className="stat-icon purple">✉</span><div><span>Emails processed</span><strong>{requests.length}</strong><small>Across your workspace</small></div></div><div className="stat-card"><span className="stat-icon amber">◈</span><div><span>Need your attention</span><strong>{grouped.attention.length}</strong><small>{grouped.attention.length ? 'Decisions waiting' : 'You are all caught up'}</small></div></div><div className="stat-card"><span className="stat-icon green">✎</span><div><span>Draft replies</span><strong>{drafts.length}</strong><small>Ready for review</small></div></div><div className="stat-card"><span className="stat-icon blue">✓</span><div><span>Handled automatically</span><strong>{grouped.completed.length}</strong><small>Without interruption</small></div></div></section><div className="dashboard-grid"><section className="inbox-panel"><div className="panel-header"><div><h2>{view === 'attention' ? 'Needs your attention' : view === 'drafts' ? 'Draft replies' : 'Email groups'}</h2><p>Organized by what needs your time next.</p></div><select className="panel-menu" defaultValue="category"><option value="category">Group by category</option><option value="priority">Group by priority</option><option value="client">Group by client</option></select></div>{loading ? <div className="loading-state">Loading your inbox…</div> : visibleEmails.length === 0 ? <div className="empty-dashboard"><div>✦</div><strong>No emails in this group</strong><span>Run a cycle when you are ready to process new messages.</span></div> : <div className="email-list">{visibleEmails.map((email) => <EmailRow key={email.request_id} email={email} selected={selected?.request_id === email.request_id} onSelect={setSelected} onAsk={(item) => { setSelected(item); showToast('Email opened. Ask your question in the detail panel.') }}/>)}</div>}</section><DetailPanel email={selected} escalation={selectedEscalation} onResolve={resolve} onAsk={ask}/></div></>}</main>{toast && <div className={`toast ${toast.type}`}>{toast.message}</div>}</div>
}
