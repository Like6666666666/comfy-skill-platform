import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { LoginPage } from '../pages/LoginPage';

const mocks = vi.hoisted(() => ({
  login: vi.fn(),
  me: vi.fn(),
  ApiError: class MockApiError extends Error {
    status: number;
    code: string;
    constructor(status: number, code: string, message: string) {
      super(message);
      this.status = status;
      this.code = code;
    }
  },
}));

vi.mock('../api/client', () => ({
  api: { auth: { login: mocks.login, me: mocks.me } },
  ApiError: mocks.ApiError,
  getAuthToken: () => window.sessionStorage.getItem('comfy_platform_token'),
  setAuthToken: (token: string) => window.sessionStorage.setItem('comfy_platform_token', token),
  clearAuthToken: () => window.sessionStorage.removeItem('comfy_platform_token'),
  setUnauthorizedHandler: vi.fn(),
}));

function renderLogin() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('LoginPage', () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    vi.clearAllMocks();
    mocks.me.mockRejectedValue(new Error('no session'));
  });

  it('提交登录表单并保存平台令牌', async () => {
    mocks.login.mockResolvedValue({
      access_token: 'jwt-token',
      token_type: 'bearer',
      expires_in: 3600,
      user: { id: 'u1', username: 'admin', role_id: 'admin', is_active: true, last_login_at: null, created_at: '2026-01-01T00:00:00Z' },
    });
    renderLogin();

    await userEvent.clear(screen.getByLabelText('密码'));
    await userEvent.type(screen.getByLabelText('密码'), 'AdminPass123!');
    await userEvent.click(screen.getByRole('button', { name: '登录' }));

    await waitFor(() => expect(mocks.login).toHaveBeenCalledWith('admin', 'AdminPass123!'));
    expect(window.sessionStorage.getItem('comfy_platform_token')).toBe('jwt-token');
  });

  it('展示后端认证错误', async () => {
    mocks.login.mockRejectedValue(new mocks.ApiError(401, 'authentication_failed', 'Invalid username or password'));
    renderLogin();

    await userEvent.type(screen.getByLabelText('密码'), 'wrong-password');
    await userEvent.click(screen.getByRole('button', { name: '登录' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('用户名或密码错误');
  });
});
