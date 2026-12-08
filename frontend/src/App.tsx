import type { ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { AuthProvider, RequireAuth } from './auth'
import Layout from './components/Layout'
import ClientsPage from './pages/ClientsPage'
import LoginPage from './pages/LoginPage'
import PeriodPage from './pages/PeriodPage'

function Protected({ children }: { children: ReactNode }) {
  return (
    <RequireAuth>
      <Layout>{children}</Layout>
    </RequireAuth>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/clients"
            element={
              <Protected>
                <ClientsPage />
              </Protected>
            }
          />
          <Route
            path="/clients/:clientId/periods/:period"
            element={
              <Protected>
                <PeriodPage />
              </Protected>
            }
          />
          <Route path="*" element={<Navigate to="/clients" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}
