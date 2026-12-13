import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { Layout } from '@/components/Layout'
import { AgentsPage } from '@/pages/AgentsPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { LoginPage } from '@/pages/LoginPage'
import { NewReviewPage } from '@/pages/NewReviewPage'
import { ProfilePage } from '@/pages/ProfilePage'
import { ReferenceLibraryPage } from '@/pages/ReferenceLibraryPage'
import { ReviewHistoryPage } from '@/pages/ReviewHistoryPage'
import { ReviewWorkspacePage } from '@/pages/ReviewWorkspacePage'
import { RulesPage } from '@/pages/RulesPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { StandardsLibraryPage } from '@/pages/StandardsLibraryPage'

export function App() {
  return (
    <TooltipProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<Layout />}>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/reviews/new" element={<NewReviewPage />} />
            <Route path="/reviews/:id" element={<ReviewWorkspacePage />} />
            <Route path="/standards" element={<StandardsLibraryPage />} />
            <Route path="/references" element={<ReferenceLibraryPage />} />
            <Route path="/rules" element={<RulesPage />} />
            <Route path="/history" element={<ReviewHistoryPage />} />
            <Route path="/agents" element={<AgentsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
      <Toaster position="bottom-right" richColors />
    </TooltipProvider>
  )
}

export default App
