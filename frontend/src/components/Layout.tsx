import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';

const WORKSPACE_NAV = [
  { to: '/canvas', label: '画布', icon: '✦', roles: ['admin', 'operator', 'viewer'] },
  { to: '/assistant', label: 'AI 助手', icon: '◎', roles: ['admin', 'operator', 'viewer'] },
];

const MANAGE_NAV = [
  { to: '/local-skills', label: '本地 Skill', icon: '◇', roles: ['admin', 'operator', 'viewer'] },
  { to: '/jobs', label: '任务记录', icon: '≡', roles: ['admin', 'operator', 'viewer'] },
  { to: '/skills', label: 'Skills（旧）', icon: '▣', roles: ['admin', 'operator', 'viewer'] },
  { to: '/servers', label: 'ComfyUI 服务器', icon: '◈', roles: ['admin'] },
  { to: '/tokens', label: 'Tokens', icon: '◉', roles: ['admin'] },
  { to: '/audit', label: '审计', icon: '☰', roles: ['admin', 'operator', 'viewer'] },
  { to: '/settings', label: '设置', icon: '⚙', roles: ['admin', 'operator', 'viewer'] },
];

type RoleName = 'admin' | 'operator' | 'viewer';

export function Layout() {
  const { user, logout, hasRole } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const isCanvas = location.pathname === '/canvas';

  const handleLogout = () => {
    logout();
    navigate('/login', { replace: true });
  };

  const visible = (roles: string[]) => hasRole(...(roles as RoleName[]));

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">C</span>
          <div>
            <strong>Comfy Skill</strong>
            <small>AI 创作画布</small>
          </div>
        </div>
        <nav className="nav-list" aria-label="主导航">
          <div className="nav-section-label">创作</div>
          {WORKSPACE_NAV.filter((item) => visible(item.roles)).map((item) => (
            <NavLink key={item.to} to={item.to} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
              <span className="nav-icon">{item.icon}</span>
              {item.label}
            </NavLink>
          ))}
          <div className="nav-section-label">管理</div>
          {MANAGE_NAV.filter((item) => visible(item.roles)).map((item) => (
            <NavLink key={item.to} to={item.to} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
              <span className="nav-icon">{item.icon}</span>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="sidebar-user">
            <span className="role-pill">{user?.role_name || user?.role_id}</span>
            <span>{user?.username}</span>
          </div>
          <button type="button" className="sidebar-logout" onClick={handleLogout}>退出登录</button>
        </div>
      </aside>
      <div className="main-shell">
        {!isCanvas && (
          <header className="topbar">
            <div className="topbar-title">画布 · AI 助手 · ComfyUI</div>
            <div className="user-box">
              <span className="role-pill">{user?.role_name || user?.role_id}</span>
              <span>{user?.username}</span>
              <button type="button" className="btn ghost small" onClick={handleLogout}>
                退出
              </button>
            </div>
          </header>
        )}
        <main className={isCanvas ? 'content canvas-host' : 'content'}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}