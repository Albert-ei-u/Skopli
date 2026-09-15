# Skopli

Skopli is an AI-assisted email operations dashboard for freelancers and solo consultants. It processes inbox requests, groups them by urgency and workflow status, drafts replies, and asks the user to make decisions only when human judgment is needed.

## What the project includes

- React + Vite dashboard frontend.
- FastAPI backend API.
- Cookie-based authentication with expiring sessions.
- Per-user requests, drafts, escalations, and billable-work data.
- Mock inbox and calendar fixtures for local development.
- Optional live IMAP inbox processing.
- AI routing through Gemini and Groq with a deterministic fallback.
- Mailbox status and IMAP verification from the Settings screen.
- Vercel configuration for the frontend.
- Render Blueprint configuration for the backend.

## Repository structure

```text
.
├── frontend/                 React/Vite application
│   ├── src/App.jsx           Dashboard UI and client API calls
│   ├── src/AuthView.jsx      Sign-in and account creation
│   ├── src/index.css         Application styles
│   ├── public/favicon.svg    Skopli logo/favicon
│   ├── vercel.json           Vercel build configuration
│   └── .env.example          Frontend environment template
├── backend/                  FastAPI application
│   ├── app/main.py           API routes and security middleware
│   ├── app/auth.py           Password and session handling
│   ├── app/db.py             SQLite persistence and data isolation
│   ├── app/agent/            AI routing and agent tools
│   ├── app/live_clients/     IMAP email integration
│   ├── fixtures/              Mock inbox and calendar data
│   └── requirements.txt       Python dependencies
├── render.yaml               Render backend deployment definition
├── DEPLOYMENT.md             Vercel and Render deployment guide
└── package.json              Root development scripts
```

## Local development

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

The frontend runs at `http://localhost:5173` by default.

Create `frontend/.env` from `frontend/.env.example`:

```env
VITE_API_BASE_URL=http://localhost:8000
```

### Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API runs at `http://localhost:8000`. The health endpoint is available at:

```text
http://localhost:8000/health
```

The root command starts both services when the dependencies are installed:

```powershell
npm install
npm run dev
```

## Backend environment variables

Copy `backend/.env.example` to `backend/.env` for local development. Never commit `.env` files or real credentials.

```env
ENVIRONMENT=development
FRONTEND_ORIGINS=http://localhost:5173
ALLOW_DEMO_USER=false

GROQ_API_KEYS=key_one,key_two
GEMINI_API_KEYS=key_one,key_two

EMAIL_ADDRESS=your_mailbox@example.com
EMAIL_APP_PASSWORD=your_mailbox_app_password
IMAP_SERVER=imap.gmail.com
```

For Gmail, use an App Password rather than the normal account password. The mailbox must have two-factor authentication enabled, and IMAP must be available.

## Authentication and credential handling

Skopli has two separate credential systems:

### Skopli account credentials

Account passwords are hashed with a per-user salt and stored in the backend database. Plain passwords are not returned to the frontend. Successful login creates an expiring HttpOnly session cookie.

Private API routes require that authenticated session. Logout revokes the session.

### Mailbox credentials

Mailbox credentials are read from the backend deployment environment. They are not sent to Vercel, exposed in the dashboard, or stored in the browser.

The Settings page calls:

```text
GET  /email/status
POST /email/verify
```

`/email/verify` attempts an IMAP login and returns only whether the connection succeeded.

## Main API routes

### Public routes

```text
POST /auth/signup
POST /auth/login
POST /auth/logout
GET  /health
```

### Authenticated routes

```text
GET  /auth/me
GET  /requests
GET  /drafts
GET  /escalations
POST /cycles/run
POST /escalations/{id}/resolve
POST /invoices/generate
POST /data/clear
GET  /email/status
POST /email/verify
```

Application records are scoped by the authenticated user ID.

## Dashboard workflow

1. Create an account or sign in.
2. Run an agent cycle from the dashboard.
3. Skopli reads mock inbox data locally, or live unread messages when mailbox credentials are configured.
4. Messages are categorized into request types such as scope change, scheduling, payment, and new task.
5. The dashboard groups messages into inbox, attention, draft, and activity views.
6. Open an email to inspect its category and related decision.
7. Resolve escalations from the email detail panel.
8. Use Settings to verify the mailbox connection.

## Testing and builds

Backend tests:

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest tests -q
```

Frontend production build:

```powershell
cd frontend
npm run build
```

## Deployment

The recommended deployment is:

- Frontend on Vercel, with the Vercel Root Directory set to `frontend`.
- Backend on Render, using `render.yaml`.

Vercel environment variable:

```env
VITE_API_BASE_URL=https://your-render-service.onrender.com
```

Render environment variables:

```env
ENVIRONMENT=production
ALLOW_DEMO_USER=false
FRONTEND_ORIGINS=https://your-project.vercel.app
GROQ_API_KEYS=...
GEMINI_API_KEYS=...
EMAIL_ADDRESS=...
EMAIL_APP_PASSWORD=...
IMAP_SERVER=imap.gmail.com
```

After the Vercel domain is known, set that exact origin in Render's `FRONTEND_ORIGINS` value and redeploy the backend.

See [DEPLOYMENT.md](DEPLOYMENT.md) for the full deployment checklist.

## Storage considerations

The current backend uses SQLite at `backend/data/skopli.db`. This is suitable for local development and a single-instance prototype. For durable production data, use managed PostgreSQL or attach persistent storage to the backend deployment before scaling or relying on data surviving redeployments.

## Security notes

- Do not commit `.env` files, API keys, mailbox passwords, SQLite databases, or runtime state.
- Keep `ALLOW_DEMO_USER=false` in production.
- Set `FRONTEND_ORIGINS` to the exact Vercel origin; do not use `*`.
- Use HTTPS in production so secure session cookies are transmitted safely.
- Rotate any credential that has ever been committed to a repository or shared publicly.
