import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import { ThemeProvider } from './theme/ThemeProvider'
import { Layout } from './components/Layout'
import { ProtectedRoute, PublicOnly } from './components/ProtectedRoute'
import { AiProvidersPage } from './pages/AiProvidersPage'
import { ChatPage } from './pages/ChatPage'
import { DashboardPage } from './pages/DashboardPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { FlashcardsPage } from './pages/FlashcardsPage'
import { LoginPage } from './pages/LoginPage'
import { QuizzesPage } from './pages/QuizzesPage'
import { RegisterPage } from './pages/RegisterPage'
import { SubjectsPage } from './pages/SubjectsPage'

export function AppRoutes() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <PublicOnly>
            <LoginPage />
          </PublicOnly>
        }
      />
      <Route
        path="/register"
        element={
          <PublicOnly>
            <RegisterPage />
          </PublicOnly>
        }
      />
      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          <Route index element={<DashboardPage />} />
          <Route path="chat" element={<ChatPage />} />
          <Route path="documents" element={<DocumentsPage />} />
          <Route path="subjects" element={<SubjectsPage />} />
          <Route path="quizzes" element={<QuizzesPage />} />
          <Route path="flashcards" element={<FlashcardsPage />} />
          <Route path="ai-providers" element={<AiProvidersPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <ThemeProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ThemeProvider>
    </BrowserRouter>
  )
}
