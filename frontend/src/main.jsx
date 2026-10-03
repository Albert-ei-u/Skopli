import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import Landing from './Landing.jsx'
import AuthPage from './AuthPage.jsx'
import Welcome from './Welcome.jsx'
import PasswordReset from './PasswordReset.jsx'

// "/" is the public homepage, "/login" and "/signup" are the account pages, the product lives under "/app".
const path = window.location.pathname.replace(/\/+$/, '') || '/'

function Page() {
  if (path.startsWith('/app')) return <App />
  if (path === '/login') return <AuthPage mode="login" />
  if (path === '/signup') return <AuthPage mode="signup" />
  if (path === '/welcome') return <Welcome />
  if (path === '/forgot-password') return <PasswordReset mode="forgot" />
  if (path === '/reset-password') return <PasswordReset mode="reset" />
  return <Landing />
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <Page />
  </StrictMode>,
)
