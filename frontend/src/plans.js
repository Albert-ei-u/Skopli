// Plans shown on the homepage and the Billing page. Prices must match the Stripe prices
// created by backend/scripts/stripe_setup.py; checkout itself goes through the backend.
export const PLANS = [
  { id: 'solo', name: 'Solo', price: 19, blurb: 'For freelancers with a few active clients.', features: ['Up to 5 clients', '500 emails / month', 'Scope checks & change-order drafts', 'Billable extras report'] },
  { id: 'pro', name: 'Pro', price: 39, featured: true, blurb: 'For full-time consultants and busy studios.', features: ['Unlimited clients', '3,000 emails / month', 'Automatic runs every 15 minutes', 'Revision tracking per client', 'Priority support'] },
  { id: 'studio', name: 'Studio', price: 99, blurb: 'For small agencies sharing client work.', features: ['Everything in Pro', '5 team seats', 'Shared client agreements', 'Monthly scope-creep report'] },
]
export const CURRENT_PLAN = { name: 'Early access', note: 'Free while Skopli is in beta.' }
