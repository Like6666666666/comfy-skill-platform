import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { TokensPage } from '../pages/TokensPage';

const mocks = vi.hoisted(() => ({
  me: vi.fn(),
  list: vi.fn(),
  create: vi.fn(),
  revoke: vi.fn(),
  usage: vi.fn(),
}));

vi.mock('../api/client', () => ({
  api: {
    auth: { me: mocks.me },
    tokens: { list: mocks.list, create: mocks.create, revoke: mocks.revoke, usage: mocks.usage },
  },
  getAuthToken: () => window.sessionStorage.getItem('comfy_platform_token'),
  setAuthToken: (token: string) => window.sessionStorage.setItem('comfy_platform_token', token),
  clearAuthToken: () => window.sessionStorage.removeItem('comfy_platform_token'),
  setUnauthorizedHandler: vi.fn(),
}));

function renderTokens(role: 'admin' | 'viewer') {
  mocks.me.mockResolvedValue({
    id: 'u1', username: role, role_id: role, is_active: true, last_login_at: null, created_at: '2026-01-01T00:00:00Z',
  });
  return render(
    <MemoryRouter>
      <AuthProvider>
        <TokensPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('TokensPage RBAC', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.setItem('comfy_platform_token', 'test-token');
  });

  it('viewer 看不到令牌管理入口和签发按钮', async () => {
    renderTokens('viewer');
    expect(await screen.findByRole('alert')).toHaveTextContent('无访问权限');
    expect(screen.queryByRole('button', { name: '签发令牌' })).not.toBeInTheDocument();
    expect(mocks.list).not.toHaveBeenCalled();
  });

  it('admin 可以查看令牌列表', async () => {
    mocks.list.mockResolvedValue([
      {
        id: 't1', name: 'agent-token', subject_type: 'agent', subject_id: 'agent-1', purpose: '测试',
        token_prefix: 'sk-platform-abc', gateway_credential_ref: null, quota_limit: 100, used_quota: 2,
        used_tokens: 100, expires_at: null, revoked_at: null, last_used_at: null, created_by: 'admin',
        created_at: '2026-01-01T00:00:00Z',
      },
    ]);
    renderTokens('admin');
    expect(await screen.findByText('agent-token')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '签发令牌' })).toBeInTheDocument();
  });
});
