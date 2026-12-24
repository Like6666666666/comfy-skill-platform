import { fireEvent, render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { SkillsPage } from '../pages/SkillsPage';

const mocks = vi.hoisted(() => ({
  me: vi.fn(),
  list: vi.fn(),
  servers: vi.fn(),
  create: vi.fn(),
  update: vi.fn(),
  remove: vi.fn(),
  importWorkflow: vi.fn(),
  dependencies: vi.fn(),
  invoke: vi.fn(),
  submit: vi.fn(),
  uploadAsset: vi.fn(),
  llmChat: vi.fn(),
}));

vi.mock('../api/client', () => ({
  api: {
    auth: { me: mocks.me },
    servers: { list: mocks.servers },
    skills: {
      list: mocks.list,
      create: mocks.create,
      update: mocks.update,
      remove: mocks.remove,
      importWorkflow: mocks.importWorkflow,
      dependencies: mocks.dependencies,
      invoke: mocks.invoke,
      submit: mocks.submit,
      uploadAsset: mocks.uploadAsset,
    },
    llm: { chat: mocks.llmChat },
  },
  getAuthToken: () => window.sessionStorage.getItem('comfy_platform_token'),
  setAuthToken: (token: string) => window.sessionStorage.setItem('comfy_platform_token', token),
  clearAuthToken: () => window.sessionStorage.removeItem('comfy_platform_token'),
  setUnauthorizedHandler: vi.fn(),
}));

const adminUser = {
  id: 'u1', username: 'admin', role_id: 'admin', is_active: true, last_login_at: null, created_at: '2026-01-01T00:00:00Z',
};

const skill = {
  id: 'skill-1', name: 'txt2img', description: 'demo', workflow_path: null,
  args_schema: { type: 'object', required: ['prompt'], properties: { prompt: { type: 'string' } } },
  defaults: { prompt: 'a cat' }, parameter_mapping: null, runtime_type: 'mock', server_id: null,
  timeout: 300, max_concurrency: 1, enabled: true, version: 1, created_by: null,
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

function renderSkills() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <SkillsPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('SkillsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.setItem('comfy_platform_token', 'test-token');
    mocks.me.mockResolvedValue(adminUser);
    mocks.servers.mockResolvedValue([]);
    mocks.list.mockResolvedValue([skill]);
    mocks.create.mockResolvedValue({ ...skill, id: 'skill-new' });
    mocks.invoke.mockResolvedValue({
      id: 'job-1', skill_id: 'skill-1', status: 'succeeded', input_args: {}, normalized_args: {},
      outputs: [{ image: 'output.png' }], error: null, external_job_id: null, server_id: null,
      attempt: 1, max_attempts: 1, retry_count: 0, actor_id: 'admin', cancel_requested: false,
      timeout_seconds: 300, started_at: null, finished_at: null, created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
    });
    mocks.llmChat.mockResolvedValue({
      choices: [{ message: { role: 'assistant', content: 'optimized prompt' } }],
    });
    mocks.uploadAsset.mockResolvedValue({
      id: 'asset-1', filename: 'ref.png', stored_filename: 'asset.bin', content_type: 'image/png',
      size_bytes: 3, created_at: '2026-01-01T00:00:00Z', comfy_input_filename: 'asset-1_ref.png', comfy_input_error: null,
    });
  });

  it('创建 Skill 时提交 JSON Schema 表单', async () => {
    renderSkills();
    expect(await screen.findByText('txt2img')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: '创建 Skill' }));
    const dialog = await screen.findByRole('dialog');
    const nameInput = within(dialog).getAllByRole('textbox')[0];
    await userEvent.clear(nameInput);
    await userEvent.type(nameInput, 'new-skill');
    await userEvent.click(within(dialog).getByRole('button', { name: '保存' }));

    await waitFor(() => expect(mocks.create).toHaveBeenCalledTimes(1));
    const payload = mocks.create.mock.calls[0][0];
    expect(payload.name).toBe('new-skill');
    expect(payload.args_schema.type).toBe('object');
  });

  it('测试调用 Skill 并展示成功输出', async () => {
    renderSkills();
    expect(await screen.findByText('txt2img')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: '测试调用' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: '同步测试调用' }));

    expect(await within(dialog).findByText('执行结果')).toBeInTheDocument();
    expect(mocks.invoke).toHaveBeenCalledWith('skill-1', { prompt: 'a cat' }, undefined);
    expect(within(dialog).getByText(/output\.png/)).toBeInTheDocument();
  });

  it('创建 Skill 时提交 parameter_mapping', async () => {
    renderSkills();
    expect(await screen.findByText('txt2img')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: '创建 Skill' }));
    const dialog = await screen.findByRole('dialog');
    const nameInput = within(dialog).getAllByRole('textbox')[0];
    await userEvent.clear(nameInput);
    await userEvent.type(nameInput, 'mapping-skill');

    const mappingInput = within(dialog).getByPlaceholderText(
      '{"prompt":"6.text","seed":"3.seed","width":"5.width"}',
    );
    fireEvent.change(mappingInput, { target: { value: '{"prompt":"6.text"}' } });
    await userEvent.click(within(dialog).getByRole('button', { name: '保存' }));

    await waitFor(() => expect(mocks.create).toHaveBeenCalledTimes(1));
    const payload = mocks.create.mock.calls[0][0];
    expect(payload.parameter_mapping).toEqual({ prompt: '6.text' });
  });

  it('测试弹窗可优化提示词并填入调用参数', async () => {
    renderSkills();
    expect(await screen.findByText('txt2img')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: '测试调用' }));
    const dialog = await screen.findByRole('dialog');

    await userEvent.click(within(dialog).getByRole('button', { name: '优化并填入 prompt' }));
    await waitFor(() => expect(mocks.llmChat).toHaveBeenCalledTimes(1));

    await userEvent.click(within(dialog).getByRole('button', { name: '同步测试调用' }));
    await waitFor(() =>
      expect(mocks.invoke).toHaveBeenCalledWith('skill-1', { prompt: 'optimized prompt' }, undefined),
    );
  });
});
