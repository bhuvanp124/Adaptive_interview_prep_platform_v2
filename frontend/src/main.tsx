import React from 'react'
import ReactDOM from 'react-dom/client'
import { ClerkProvider } from '@clerk/clerk-react'
import App from './App'
import './index.css'

const PUBLISHABLE_KEY = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY

if (!PUBLISHABLE_KEY) {
  console.error("Missing VITE_CLERK_PUBLISHABLE_KEY in frontend/.env")
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {PUBLISHABLE_KEY ? (
      <ClerkProvider publishableKey={PUBLISHABLE_KEY} afterSignOutUrl="/">
        <App />
      </ClerkProvider>
    ) : (
      <div className="min-h-screen flex items-center justify-center bg-background text-foreground p-6">
        <div className="max-w-md w-full bg-card border border-border rounded-xl p-6 shadow-sm space-y-3">
          <h1 className="text-xl font-bold">InterviewAI Configuration Required</h1>
          <p className="text-sm text-muted-foreground">
            <code>VITE_CLERK_PUBLISHABLE_KEY</code> is not set in <code>frontend/.env</code>.
          </p>
          <p className="text-xs text-muted-foreground">
            Add your Clerk publishable key to <code>frontend/.env</code> and restart the Vite dev server to enable authentication and the interview dashboard.
          </p>
        </div>
      </div>
    )}
  </React.StrictMode>,
)
