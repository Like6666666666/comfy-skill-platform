import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { Link } from 'react-router-dom';
import { api, getAuthToken } from '../api/client';
import type {
  AssistantOutput,
  AssistantToolEvent,
  LocalSkillPackage,
  ModelProvider,
  Server,
} from '../types';

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'error';
  content: string;
  toolEvents?: AssistantToolEvent[];
  outputs?: AssistantOutput[];
  previewUrls?: Record<string, string>;
}

function newMessageId() {
  return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function AssistantPage() {
  const [providers, setProviders] = useState<ModelProvider[]>([]);
  const [servers, setServers] = useState<Server[]>([]);
  const [skills, setSkills] = useState<LocalSkillPackage[]>([]);
  const [providerId, setProviderId] = useState('');
  const [serverId, setServerId] = useState('');
  const [skillId, setSkillId] = useState('');
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [loadingConfig, setLoadingConfig] = useState(true);
  const [configError, setConfigError] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'assistant',
      content:
        '你好，我是 ComfySkill AI 助手。先在「设置」接入 DeepSeek / 火山 / 百炼 / New API，再在「本地 Skill」导入包含 ComfyUI 工作流的 zip/json 包，然后就可以直接让我生成图片或视频。',
    },
  ]);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoadingConfig(true);
      const results = await Promise.allSettled([
        api.modelProviders.list(),
        api.servers.list(),
        api.localSkills.list(),
      ]);
      if (cancelled) return;
      if (results[0].status === 'fulfilled') {
        setProviders(results[0].value);
        const defaultProvider = results[0].value.find((item) => item.is_default && item.enabled) || results[0].value.find((item) => item.enabled);
        if (defaultProvider) setProviderId(defaultProvider.id);
      }
      if (results[1].status === 'fulfilled') setServers(results[1].value);
      if (results[2].status === 'fulfilled') setSkills(results[2].value);
      const failed = results.find((item) => item.status === 'rejected');
      setConfigError(failed ? '部分配置加载失败，请确认后端服务已启动并已登录。' : null);
      setLoadingConfig(false);
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, sending]);

  const enabledProviders = useMemo(() => providers.filter((item) => item.enabled), [providers]);
  const enabledSkills = useMemo(() => skills.filter((item) => item.enabled), [skills]);
  const nativeServers = useMemo(
    () => servers.filter((item) => item.enabled && item.metadata_json?.provider_type === 'native'),
    [servers],
  );

  const resolveOutputPreviews = async (outputs: AssistantOutput[]) => {
    const previews: Record<string, string> = {};
    const token = getAuthToken();
    await Promise.all(
      outputs.map(async (output) => {
        try {
          const response = await fetch(output.url, {
            headers: token ? { Authorization: `Bearer ${token}` } : undefined,
          });
          if (!response.ok) return;
          const blob = await response.blob();
          previews[output.asset_id] = URL.createObjectURL(blob);
        } catch {
          // Preview is optional; the direct URL remains available.
        }
      }),
    );
    return previews;
  };

  const send = async () => {
    const text = input.trim();
    if (!text || sending) return;
    if (!providerId) {
      setMessages((prev) => [
        ...prev,
        { id: newMessageId(), role: 'error', content: '请先在「设置」中添加并启用一个模型 Provider。' },
      ]);
      return;
    }

    const userMessage: ChatMessage = { id: newMessageId(), role: 'user', content: text };
    const history = messages
      .filter((item) => item.role === 'user' || item.role === 'assistant')
      .map((item) => ({ role: item.role as 'user' | 'assistant', content: item.content }));
    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setSending(true);

    try {
      const response = await api.assistant.chat({
        message: text,
        history,
        provider_id: providerId,
        server_id: serverId || null,
        local_skill_ids: skillId ? [skillId] : [],
      });
      const previewUrls = await resolveOutputPreviews(response.outputs);
      setMessages((prev) => [
        ...prev,
        {
          id: newMessageId(),
          role: 'assistant',
          content: response.reply,
          toolEvents: response.tool_events,
          outputs: response.outputs,
          previewUrls,
        },
      ]);
    } catch (error) {
      const message = error instanceof Error ? error.message : '助手请求失败';
      setMessages((prev) => [...prev, { id: newMessageId(), role: 'error', content: message }]);
    } finally {
      setSending(false);
    }
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1>AI 助手</h1>
          <p className="muted">对话式调用模型、本地 Skill 与原生 ComfyUI 8188。</p>
        </div>
        <div className="toolbar" style={{ marginBottom: 0 }}>
          <Link className="btn secondary small" to="/settings">模型设置</Link>
          <Link className="btn secondary small" to="/local-skills">导入 Skill</Link>
          <Link className="btn secondary small" to="/servers">ComfyUI 服务器</Link>
        </div>
      </div>

      <section className="panel assistant-config">
        <div className="field">
          <label htmlFor="assistant-provider">模型 Provider</label>
          <select id="assistant-provider" value={providerId} onChange={(event) => setProviderId(event.target.value)} disabled={loadingConfig}>
            <option value="">{loadingConfig ? '加载中…' : '请选择模型'}</option>
            {enabledProviders.map((provider) => (
              <option key={provider.id} value={provider.id}>
                {provider.name}（{provider.vendor}/{provider.mode}）
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="assistant-server">ComfyUI 服务器</label>
          <select id="assistant-server" value={serverId} onChange={(event) => setServerId(event.target.value)}>
            <option value="">自动选择</option>
            {servers.map((server) => (
              <option key={server.id} value={server.id}>
                {server.name} · {server.base_url}
                {server.metadata_json?.provider_type === 'native' ? ' · native' : ' · proxy'}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="assistant-skill">本地 Skill</label>
          <select id="assistant-skill" value={skillId} onChange={(event) => setSkillId(event.target.value)}>
            <option value="">全部已启用 Skill</option>
            {enabledSkills.map((skill) => (
              <option key={skill.id} value={skill.id}>
                {skill.name}{skill.has_workflow ? '（含工作流）' : '（仅说明）'}
              </option>
            ))}
          </select>
        </div>
      </section>

      {configError && <div className="error-banner">{configError}</div>}
      {!loadingConfig && enabledProviders.length === 0 && (
        <div className="error-banner">
          尚未配置模型 API。请先到 <Link to="/settings">设置页</Link> 添加 DeepSeek、火山、百炼或 New API 网关。
        </div>
      )}
      {nativeServers.length === 0 && (
        <div className="hint-banner">
          未发现 native 模式服务器。生成图片/视频前，请在 <Link to="/servers">Servers 页</Link> 添加
          http://127.0.0.1:8188，并在 metadata 中设置 provider_type=native。
        </div>
      )}

      <section className="panel assistant-chat-panel">
        <div className="assistant-messages" ref={scrollRef}>
          {messages.map((message) => (
            <article key={message.id} className={`chat-message ${message.role}`}>
              <div className="chat-role">{message.role === 'user' ? '我' : message.role === 'error' ? '错误' : '助手'}</div>
              <div className="chat-content">
                <p>{message.content}</p>
                {message.toolEvents && message.toolEvents.length > 0 && (
                  <div className="tool-event-list">
                    {message.toolEvents.map((event, index) => (
                      <div key={`${event.name}-${index}`} className={`tool-event ${event.status}`}>
                        <strong>{event.name}</strong>
                        <span>{event.summary}</span>
                      </div>
                    ))}
                  </div>
                )}
                {message.outputs && message.outputs.length > 0 && (
                  <div className="output-grid">
                    {message.outputs.map((output) => {
                      const preview = message.previewUrls?.[output.asset_id];
                      const isImage = output.content_type.startsWith('image/');
                      const isVideo = output.content_type.startsWith('video/');
                      return (
                        <div key={output.asset_id} className="output-card">
                          {isImage && preview && <img src={preview} alt={output.filename} />}
                          {isVideo && preview && <video src={preview} controls />}
                          {!preview && isImage && <img src={output.url} alt={output.filename} />}
                          {!preview && isVideo && <video src={output.url} controls />}
                          <a href={output.url} target="_blank" rel="noreferrer">{output.filename}</a>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </article>
          ))}
          {sending && (
            <article className="chat-message assistant">
              <div className="chat-role">助手</div>
              <div className="chat-content"><p className="muted">正在调用模型与 ComfyUI，请稍候…</p></div>
            </article>
          )}
        </div>
        <div className="assistant-composer">
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={onKeyDown}
            placeholder="例如：用本地文生图 Skill 生成一张赛博朋克风格的城市夜景，1024x1024"
            rows={3}
            disabled={sending}
          />
          <button type="button" className="btn" onClick={() => void send()} disabled={sending || !input.trim()}>
            {sending ? '生成中…' : '发送'}
          </button>
        </div>
      </section>
    </>
  );
}
