import { useEffect, useRef, useState } from 'react'
import { PLANS, CURRENT_PLAN } from './plans'
import { TESTIMONIALS } from './testimonials'
import './landing.css'

const SIGNUP_URL = '/signup'
const LOGIN_URL = '/login'

function Check() {
  return <svg className="l-check" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5 10 17 19 7"/></svg>
}

function Wordmark() {
  return (
    <a href="/" className="l-brand" aria-label="Skopli home">
      <span className="l-mark">s</span>
      <span className="l-wordmark"><i>skopli</i><b>.</b></span>
    </a>
  )
}

/* A static picture of the product: the client email on the left, Skopli's verdict on the right. */
function HeroDemo() {
  return (
    <div className="l-demo" aria-label="Example: Skopli flags a client request as billable extra work">
      <div className="l-demo-email">
        <div className="l-demo-top"><span className="l-dot"/><span className="l-dot"/><span className="l-dot"/><span className="l-demo-title">Inbox</span></div>
        <div className="l-demo-from"><span className="l-avatar">G</span><div><b>Grace · Bright Bakery</b><span>New features for the website</span></div></div>
        <p>
          The website is looking great! Before launch we'd like
          customers to <mark>order cakes online and pay by card</mark>,
          a <mark>login so regulars can see past orders</mark>, and
          <mark> 2 more pages</mark>: Catering and Careers.
        </p>
        <p className="l-demo-quote">“I assume this is all part of what we agreed.”</p>
      </div>
      <div className="l-demo-verdict">
        <div className="l-demo-head"><span className="l-label">Scope check</span><span className="l-stamp">Billable<small>extra work</small></span></div>
        <ul className="l-clauses">
          <li><span>§</span>Not included: Online ordering and payments</li>
          <li><span>§</span>Not included: Customer login accounts</li>
          <li><span>§</span>Deliverables: 5 pages. Asked for 7</li>
        </ul>
        <div className="l-price"><strong>$1,560</strong><span>26 h × $60/h</span></div>
        <div className="l-draft">
          <span className="l-label">Draft reply · ready in Gmail</span>
          <p>Hi Grace, thanks! These are outside the original scope, so I'd handle them as an add-on: about 26 hours, $1,560. Shall I send a change order?</p>
        </div>
      </div>
    </div>
  )
}

/* Slideshow: arrows, dots, swipe, arrow keys; auto-advances unless hovered or reduced motion is on. */
function Slideshow({ slides, label, interval = 6000 }) {
  const [index, setIndex] = useState(0)
  const [paused, setPaused] = useState(false)
  const touch = useRef(null)
  const count = slides.length
  const go = (i) => setIndex((i + count) % count)

  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (paused || reduce || count < 2) return
    const t = setTimeout(() => setIndex((i) => (i + 1) % count), interval)
    return () => clearTimeout(t)
  }, [index, paused, count, interval])

  if (!count) return null
  return (
    <div
      className="l-slides" role="region" aria-roledescription="carousel" aria-label={label}
      onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}
      onKeyDown={(e) => { if (e.key === 'ArrowRight') go(index + 1); if (e.key === 'ArrowLeft') go(index - 1) }}
      onTouchStart={(e) => { touch.current = e.touches[0].clientX }}
      onTouchEnd={(e) => { if (touch.current == null) return; const dx = e.changedTouches[0].clientX - touch.current; if (Math.abs(dx) > 40) go(index + (dx < 0 ? 1 : -1)); touch.current = null }}
    >
      <div className="l-track" style={{ transform: `translateX(-${index * 100}%)` }}>
        {slides.map((slide, i) => (
          <div key={i} className="l-slide" role="group" aria-roledescription="slide" aria-label={`${i + 1} of ${count}`} aria-hidden={i !== index}>{slide}</div>
        ))}
      </div>
      {count > 1 && (
        <div className="l-slide-nav">
          <button className="l-arrow" onClick={() => go(index - 1)} aria-label="Previous slide">‹</button>
          <div className="l-dots">
            {slides.map((_, i) => <button key={i} className={i === index ? 'active' : ''} onClick={() => go(i)} aria-label={`Go to slide ${i + 1}`} aria-current={i === index}/>)}
          </div>
          <button className="l-arrow" onClick={() => go(index + 1)} aria-label="Next slide">›</button>
        </div>
      )}
    </div>
  )
}

// Screenshots of the real app (frontend/public/screens), taken from an example account.
const SCREENS = [
  { src: '/screens/inbox.png', url: 'app/inbox', title: 'Every request, checked against the agreement', text: 'Bright Bakery asked for online ordering, logins and two extra pages. Skopli found all three in “Not included”, priced them at $1,320 and drafted the reply.' },
  { src: '/screens/overview.png', url: 'app/overview', title: 'Your recovered revenue at a glance', text: 'Billable extras caught, decisions waiting on you, and drafts ready to send, across every client.' },
  { src: '/screens/clients.png', url: 'app/clients', title: 'What each client agreed to', text: 'Included work, exclusions, revision rounds used and extras caught per client. Skopli reads every email against this.' },
  { src: '/screens/inbox-dark.png', url: 'app/inbox', title: 'Light or dark, on any screen', text: 'The same inbox in dark mode. Skopli follows your system setting, or pick one in Settings.' },
]

function ScreenSlide({ s }) {
  return (
    <figure className="l-screen">
      <div className="l-browser">
        <div className="l-browser-bar"><span className="l-dot"/><span className="l-dot"/><span className="l-dot"/><span className="l-browser-url">/{s.url.replace('app/', 'app#')}</span></div>
        <img src={s.src} alt={s.title} width="1440" height="900" loading="lazy"/>
      </div>
      <figcaption><h3>{s.title}</h3><p>{s.text}</p></figcaption>
    </figure>
  )
}

function TestimonialSlide({ t }) {
  return (
    <figure className="l-testimonial">
      <blockquote>“{t.quote}”</blockquote>
      <figcaption>
        <span className="l-avatar">{t.name.split(' ').map((w) => w[0]).slice(0, 2).join('')}</span>
        <span><b>{t.name}</b>{[t.role, t.location].filter(Boolean).join(' · ')}</span>
        {t.recovered ? <span className="l-recovered">${t.recovered.toLocaleString()} recovered</span> : null}
      </figcaption>
    </figure>
  )
}

const STEPS = [
  { n: '01', title: 'Add what each client agreed to', text: 'Paste the deliverables, what’s not included, revision rounds and your rate for extras. One minute per client.' },
  { n: '02', title: 'Skopli reads new client email', text: 'Only mail from your clients. It checks every request against that client’s agreement, line by line.' },
  { n: '03', title: 'You approve, then send', text: 'Extra work comes back priced, with a polite change-order reply in your Drafts. Nothing is ever sent without you.' },
]

const FEATURES = [
  { title: 'Scope check on every request', text: 'In scope, billable extra, or unclear, with the exact contract line it’s based on.' },
  { title: 'Change orders, already written', text: 'A friendly reply that names the price and asks to go ahead. Saved to your Gmail drafts.' },
  { title: 'Revision rounds, counted', text: '“Revision 3 of 2” gets caught before you’ve quietly done it for free.' },
  { title: 'Money stays your call', text: 'Anything about invoices or late payment always comes to you. Skopli never decides on money.' },
  { title: 'Only your client email', text: 'Newsletters and everyone else are left untouched. Skopli reads mail from your clients, nothing more.' },
  { title: 'A running total', text: 'See exactly how much extra work you caught, and turn it into billable hours.' },
]

const FAQ = [
  { q: 'Does Skopli send emails for me?', a: 'No. It writes draft replies and saves them to your Drafts folder. You read, edit and send them yourself.' },
  { q: 'Which emails does it read?', a: 'Only new, unread email from the clients you’ve added, from the last 14 days. Newsletters, notifications and everyone else are skipped and stay unread.' },
  { q: 'What if a request is unclear?', a: 'Skopli asks you instead of guessing: “Grace asked for a booking calendar. Your scope lists a contact form. In scope or billable?” One click and it’s recorded.' },
  { q: 'Do I need a written contract?', a: 'No, just the list of what you agreed to deliver and what you didn’t. If it was in an email or a proposal, paste that in.' },
  { q: 'Which email providers work?', a: 'Gmail and Google Workspace, connected with an app password. Skopli opens your inbox read-only to find client email.' },
  { q: 'Who is it for?', a: 'Freelancers and small studios doing fixed-price or retainer work (designers, developers, marketers) where “one small change” adds up.' },
]

const PHRASES = ['“Can you just add…”', '“Quick tweak…”', '“I assume that’s included…”', '“One more round…”', '“While you’re at it…”', '“Shouldn’t take long…”', '“Small favour…”']

export default function Landing() {
  const [open, setOpen] = useState(0)
  const pageRef = useRef(null)

  useEffect(() => {
    const page = pageRef.current
    const items = page.querySelectorAll('.reveal')
    if (!('IntersectionObserver' in window) || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      items.forEach((el) => el.classList.add('in'))
      return
    }
    page.classList.add('motion')
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => { if (entry.isIntersecting) { entry.target.classList.add('in'); observer.unobserve(entry.target) } })
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.12 })
    items.forEach((el) => observer.observe(el))
    return () => observer.disconnect()
  }, [])
  const [menu, setMenu] = useState(false)

  return (
    <div className="l-page" ref={pageRef}>
      <header className="l-nav">
        <Wordmark/>
        <nav className={`l-links ${menu ? 'open' : ''}`} aria-label="Main">
          <a href="#how" onClick={() => setMenu(false)}>How it works</a>
          <a href="#examples" onClick={() => setMenu(false)}>Product</a>
          <a href="#features" onClick={() => setMenu(false)}>Features</a>
          <a href="#pricing" onClick={() => setMenu(false)}>Pricing</a>
          <a href="#faq" onClick={() => setMenu(false)}>FAQ</a>
        </nav>
        <div className="l-nav-cta">
          <a href={LOGIN_URL} className="l-btn ghost">Sign in</a>
          <a href={SIGNUP_URL} className="l-btn dark">Start free</a>
          <button className="l-menu" aria-label="Menu" aria-expanded={menu} onClick={() => setMenu((m) => !m)}>☰</button>
        </div>
      </header>

      <main>
        <section className="l-hero">
          <div className="l-hero-copy">
            <span className="l-pill"><span className="l-pill-dot"/>For freelancers & small studios</span>
            <h1>Stop doing <em>free work.</em></h1>
            <p className="l-lead">
              Skopli reads your client email, checks every request against what you agreed,
              and drafts the change order when it’s extra work.
            </p>
            <div className="l-cta">
              <a href={SIGNUP_URL} className="l-btn money lg">Start free <span aria-hidden="true">→</span></a>
              <a href="#how" className="l-btn ghost lg">See how it works</a>
            </div>
            <p className="l-fine">{CURRENT_PLAN.note} No credit card. Works with Gmail.</p>
          </div>
          <HeroDemo/>
        </section>

        <section className="l-strip">
          <div className="l-ticker" aria-label="Things clients say">
            {[0, 1].map((copy) => (
              <p key={copy} aria-hidden={copy === 1}>{PHRASES.map((p) => <span key={p}>{p}</span>)}</p>
            ))}
          </div>
        </section>

        <section className="l-problem reveal">
          <div className="l-problem-head">
            <span className="l-label">The problem</span>
            <h2>Scope creep doesn’t arrive as a contract change. <i>It arrives as an email.</i></h2>
          </div>
          <div className="l-problem-body">
            <p>A client asks for “a small change”. You’re busy, you want to keep them happy, and checking the agreement feels awkward. So you just do it.</p>
            <p>Then it happens again. By the end of the project you’ve built pages, features and revision rounds nobody paid for.</p>
            <p><b>Skopli does the awkward part:</b> it checks every request against the agreement, prices the extra, and writes the reply, so saying “that’s an add-on” takes one click.</p>
          </div>
        </section>

        <section className="l-how reveal" id="how">
          <span className="l-label">How it works</span>
          <h2>Set up in five minutes. Protected on every email.</h2>
          <ol className="l-steps">
            {STEPS.map((s, i) => (
              <li key={s.n} className="reveal" style={{ '--d': i }}><span className="l-step-n">{s.n}</span><h3>{s.title}</h3><p>{s.text}</p></li>
            ))}
          </ol>
        </section>

        <section className="l-scenarios reveal" id="examples">
          <div className="l-scenarios-head">
            <span className="l-label">Inside the app</span>
            <h2>See Skopli at work.</h2>
            <p>Real screens from the app. The clients and emails are an example account, checked by Skopli’s actual scope engine.</p>
          </div>
          <Slideshow label="App screenshots" slides={SCREENS.map((s) => <ScreenSlide key={s.src} s={s}/>)}/>
        </section>

        {TESTIMONIALS.length > 0 && (
          <section className="l-testimonials" id="stories">
            <span className="l-label">What freelancers say</span>
            <h2>From people using Skopli.</h2>
            <Slideshow label="Testimonials" interval={8000} slides={TESTIMONIALS.map((t) => <TestimonialSlide key={t.name + t.quote} t={t}/>)}/>
          </section>
        )}

        <section className="l-features reveal" id="features">
          <span className="l-label">What you get</span>
          <h2>Everything between “quick question” and “that’ll be $1,560”.</h2>
          <div className="l-feature-grid">
            {FEATURES.map((f, i) => (
              <div key={f.title} className="l-feature reveal" style={{ '--d': i }}><Check/><h3>{f.title}</h3><p>{f.text}</p></div>
            ))}
          </div>
        </section>

        <section className="l-pricing reveal" id="pricing">
          <span className="l-label">Pricing</span>
          <h2>Pays for itself with one caught request.</h2>
          <p className="l-pricing-note"><b>{CURRENT_PLAN.name}:</b> {CURRENT_PLAN.note} These are the plans after the beta.</p>
          <div className="l-plans">
            {PLANS.map((p, i) => (
              <div key={p.id} className={`l-plan reveal ${p.featured ? 'featured' : ''}`} style={{ '--d': i }}>
                {p.featured && <span className="l-ribbon">Most popular</span>}
                <h3>{p.name}</h3>
                <div className="l-plan-price"><strong>${p.price}</strong><span>/ month</span></div>
                <p>{p.blurb}</p>
                <a href={SIGNUP_URL} className={`l-btn ${p.featured ? 'money' : 'ghost'} block`}>Start free</a>
                <ul>{p.features.map((f) => <li key={f}><Check/>{f}</li>)}</ul>
              </div>
            ))}
          </div>
        </section>

        <section className="l-faq reveal" id="faq">
          <div>
            <span className="l-label">FAQ</span>
            <h2>Questions, answered.</h2>
          </div>
          <div className="l-faq-list">
            {FAQ.map((f, i) => (
              <div key={f.q} className={`l-faq-item ${open === i ? 'open' : ''}`}>
                <button aria-expanded={open === i} onClick={() => setOpen(open === i ? -1 : i)}>{f.q}<span aria-hidden="true">{open === i ? '−' : '+'}</span></button>
                {open === i && <p>{f.a}</p>}
              </div>
            ))}
          </div>
        </section>

        <section className="l-final reveal">
          <h2>Your next client email might be worth <em>$1,560.</em></h2>
          <p>Add your first client and let Skopli check the next request.</p>
          <a href={SIGNUP_URL} className="l-btn money lg">Start free <span aria-hidden="true">→</span></a>
        </section>
      </main>

      <footer className="l-footer">
        <Wordmark/>
        <p>Catch scope creep in your inbox.</p>
        <nav aria-label="Footer">
          <a href="#how">How it works</a><a href="#pricing">Pricing</a><a href="#faq">FAQ</a><a href={LOGIN_URL}>Sign in</a>
        </nav>
        <span className="l-copy">© {new Date().getFullYear()} Skopli</span>
      </footer>
    </div>
  )
}
