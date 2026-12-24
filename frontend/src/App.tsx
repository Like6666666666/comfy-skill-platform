import { Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './auth/AuthContext';
import { Layout } from './components/Layout';
import { LoadingState } from './components/StateViews';
import { AssistantPage } from './pages/AssistantPage';
import { AuditPage } from './pages/AuditPage';
import { CanvasPage } from './pages/CanvasPage';
import { JobsPage } from './pages/JobsPage';
import { LocalSkillsPage } from './pages/LocalSkillsPage';
import { LoginPage } from './pages/LoginPage';
import { ServersPage } from './pages/ServersPage';
import { SettingsPage } from './pages/SettingsPage';
import { SkillsPage } from './pages/SkillsPage';
import { TokensPage } from './pages/TokensPage';
import type { Role } from './types';
import type { ReactNode } from 'react';

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <LoadingState label="正在恢复登录状态…" />;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function AdminRoute({ children }: { children: ReactNode }) {
  const { user, loading, hasRole } = useAuth();
  if (loading) return <LoadingState />;
  if (!user) return <Navigate to="/login" replace />;
  if (!hasRole('admin' as Role)) {
    return (
      <div className="state-box error-state">
        <div className="state-title">无访问权限</div>
        <p>Tokens 与 Servers 管理仅对 admin 角色开放。</p>
      </div>
    );
  }
  return <>{children}</>;
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          element={
            <RequireAuth>
              <Layout />
            </RequireAuth>
          }
        >
          <Route path="/" element={<Navigate to="/canvas" replace />} />
          <Route path="/canvas" element={<CanvasPage />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/jobs" element={<JobsPage />} />
          <Route path="/skills" element={<SkillsPage />} />
          <Route path="/local-skills" element={<LocalSkillsPage />} />
          <Route path="/servers" element={<AdminRoute><ServersPage /></AdminRoute>} />
          <Route path="/tokens" element={<AdminRoute><TokensPage /></AdminRoute>} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/canvas" replace />} />
      </Routes>
    </AuthProvider>
  );
}
