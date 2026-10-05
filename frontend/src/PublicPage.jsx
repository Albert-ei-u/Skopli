import { useEffect, useState } from 'react'
import './auth.css'

const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const money = (n) => `$${Number(n || 0).toLocaleString(undefined, { maximumFractionDigits: 2 })}`
const longDate = (iso) => iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' }) : ''

// What a client sees when they open a link from a Skopli user: an invoice, or a change order to approve.
export default function PublicPage() {
  const token = window.location.pathname.split('/p/')[1]?.replace(/\/+$/, '') || ''
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [answered, setAnswered] = useState(null)

  useEffect(() => {
    fetch(`${API}/public/${encodeURIComponent(token)}`).then(async (r) => {
      const body = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(body.detail || 'This link is invalid or has expired.')
      setData(body)
      setAnswered(body.answered || null)
    }).catch((e) => setError(e.message === 'Failed to fetch' ? 'Can’t load this page right now. Please try again in a moment.' : e.message))
  }, [token])

  const respond = async (answer) => {
    setBusy(answer)
    try {
      const r = await fetch(`${API}/public/${encodeURIComponent(token)}/answer`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answer }) })
      const body = await r.json().catch(() => ({}))
      if (!r.ok && r.status !== 409) throw new Error(body.detail || 'Something went wrong.')
      setAnswered(answer)
    } catch (e) { setError(e.message) } finally { setBusy('') }
  }

  const from = data?.from?.name || 'Your freelancer'

  return (
    <div className="pub-page">
      <main className="pub-card">
        {error && <><h1>Link not available</h1><p className="a-sub">{error}</p></>}
        {!error && !data && <p className="a-sub">Loading…</p>}

        {data?.kind === 'approval' && (() => {
          const r = data.request
          return (
            <>
              <span className="pub-label">Change order from {from}</span>
              <h1>{r.summary}</h1>
              <p className="a-sub">This request is outside what was originally agreed, so it would be done as a paid add-on.</p>
              {r.contract_ref && <div className="pub-clause">§ {r.contract_ref}</div>}
              <div className="pub-price"><strong>{money(r.amount)}</strong>{r.hours ? <span>about {r.hours} hours</span> : <span>fixed price</span>}</div>
              {answered === 'approve' && <div className="a-alert ok">✓ Approved. {from} has been told and will get started. Thank you!</div>}
              {answered === 'decline' && <div className="a-alert">You declined this add-on. {from} has been told. Thanks for letting them know.</div>}
              {!answered && (
                <div className="pub-actions">
                  <button className="a-submit" onClick={() => respond('approve')} disabled={!!busy}>{busy === 'approve' ? 'Approving…' : `Approve · ${money(r.amount)}`}</button>
                  <button className="pub-decline" onClick={() => respond('decline')} disabled={!!busy}>{busy === 'decline' ? 'Saving…' : 'No thanks'}</button>
                </div>
              )}
              <p className="pub-fine">Questions? Just reply to {from}’s email{data.from.email ? ` (${data.from.email})` : ''}.</p>
            </>
          )
        })()}

        {data?.kind === 'invoice' && (() => {
          const inv = data.invoice
          return (
            <>
              <div className="pub-inv-head">
                <div><span className="pub-label">Invoice from {from}</span><h1>{inv.number}</h1></div>
                <span className={`pub-status s-${inv.status}`}>{inv.status === 'paid' ? 'Paid' : `Due ${longDate(inv.due_date)}`}</span>
              </div>
              <table className="pub-table">
                <tbody>
                  {inv.items.map((i) => <tr key={i.entry_id}><td>{i.description}{i.hours ? <small>{i.hours} h{i.rate ? ` × ${money(i.rate)}` : ''}</small> : null}</td><td>{money(i.amount)}</td></tr>)}
                </tbody>
                <tfoot><tr><td>Total</td><td>{money(inv.total_amount)}</td></tr></tfoot>
              </table>
              {inv.notes && <p className="pub-notes">{inv.notes}</p>}
              <div className="pub-actions"><button className="pub-decline" onClick={() => window.print()}>Print or save as PDF</button></div>
              <p className="pub-fine">Issued {longDate(inv.created_at)} to {inv.client_name}. Questions? Reply to {from}{data.from.email ? ` at ${data.from.email}` : ''}.</p>
            </>
          )
        })()}
      </main>
      <p className="pub-brand">Sent with <a href="/">skopli<b>.</b></a></p>
    </div>
  )
}
