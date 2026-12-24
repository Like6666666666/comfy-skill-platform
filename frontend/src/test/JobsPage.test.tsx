import { render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { JobsPage } from '../pages/JobsPage';

const mocks = vi.hoisted(() => ({
  me: vi.fn(),
  list: vi.fn(),
  get: vi.fn(),
  events: vi.fn(),
  cancel: vi.fn(),
}));

vi.mock('../api/client', () => ({
  api: {
    auth: { me: mocks.me },
    jobs: { list: mocks.list, get: mocks.get, events: mocks.events, cancel: mocks.cancel },
  },
  getAuthToken: () => window.sessionStorage.getItem('comfy_platform_token'),
  setAuthToken: (token: string) => window.sessionStorage.setItem('comfy_platform_token', token),
  clearAuthToken: () => window.sessionStorage.removeItem('comfy_platform_token'),
  setUnauthorizedHandler: vi.fn(),
}));

const job = {
  id: 'job-1234567890', skill_id: 'skill-1', status: 'succeeded', input_args: {}, normalized_args: {},
  outputs: [{ image: 'a.png' }], error: null, external_job_id: null, server_id: null,
  attempt: 1, max_attempts: 1, retry_count: 0, actor_id: 'admin', cancel_requested: false,
  timeout_seconds: 300, started_at: '2026-01-01T00:00:01Z', finished_at: '2026-01-01T00:00:02Z',
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:02Z',
};

describe('JobsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.setItem('comfy_platform_token', 'test-token');
    mocks.me.mockResolvedValue({ id: 'u1', username: 'admin', role_id: 'admin', is_active: true, last_login_at: null, created_at: '2026-01-01T00:00:00Z' });
    mocks.list.mockResolvedValue([job]);
    mocks.get.mockResolvedValue(job);
    mocks.events.mockResolvedValue([
      { id: 'e1', job_id: job.id, event_type: 'queued', status: 'queued', message: 'Job queued', payload: {}, actor_id: 'admin', created_at: '2026-01-01T00:00:00Z' },
      { id: 'e2', job_id: job.id, event_type: 'succeeded', status: 'succeeded', message: 'Job succeeded', payload: {}, actor_id: null, created_at: '2026-01-01T00:00:02Z' },
    ]);
  });

  it('打开任务详情并展示事件时间线', async () => {
    render(
      <MemoryRouter initialEntries={['/jobs']}>
        <AuthProvider>
          <JobsPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText('job-1234')).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole('button', { name: '查看详情' })[0]);

    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByText('事件时间线')).toBeInTheDocument();
    expect(within(dialog).getByText('Job queued')).toBeInTheDocument();
    await waitFor(() => expect(mocks.events).toHaveBeenCalledWith(job.id));
  });
});
