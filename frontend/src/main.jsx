import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import Landing from './Landing.jsx'
import AuthPage from './AuthPage.jsx'

// "/" is the public homepage, "/login" and "/signup" are the account pages, the product lives under "/app".
const path = window.location.pathname.replace(/\/+$/, '') || '/'

function Page() {
  if (path.startsWith('/app')) return <App />
  if (path === '/login') return <AuthPage mode="login" />
  if (path === '/signup') return <AuthPage mode="signup" />
  return <Landing />
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <Page />
  </StrictMode>,
)
