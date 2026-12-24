import { FormEvent, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import { ApiError } from '../api/client';

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (user) return <Navigate to="/jobs" replace />;

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (!username.trim() || !password) {
      setError('请输入用户名和密码');
      return;
    }
    setSubmitting(true);
    try {
      await login(username.trim(), password);
      navigate('/jobs', { replace: true });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.code === 'validation_failed')) {
        setError('用户名或密码错误，或账号已被停用');
      } else {
        setError(err instanceof Error ? err.message : '登录失败');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={handleSubmit} data-testid="login-form">
        <div className="login-logo">
          <span className="brand-mark">C</span>
          <div>
            <strong>Comfy Skill AI 助手</strong>
            <div className="muted">模型 API · 本地 Skill · ComfyUI 生成</div>
          </div>
        </div>
        {error && (
          <div className="login-error" role="alert" data-testid="login-error">
            {error}
          </div>
        )}
        <div className="field">
          <label htmlFor="username">用户名</label>
          <input
            id="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            autoComplete="username"
            required
          />
        </div>
        <div className="field">
          <label htmlFor="password">密码</label>
          <input
            id="password"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
            required
          />
        </div>
        <button className="btn" type="submit" disabled={submitting} style={{ width: '100%' }}>
          {submitting ? '登录中…' : '登录'}
        </button>
        <p className="login-note">
          前端仅保存平台登录令牌到 sessionStorage，不保存 New API 供应商 Key、ComfyUI Bearer Token 或其他上游密钥。
        </p>
      </form>
    </div>
  );
}
