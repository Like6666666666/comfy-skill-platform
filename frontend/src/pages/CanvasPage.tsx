import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError, getAuthToken } from '../api/client';
import type {
  CanvasOutput,
  LocalSkillPackage,
  ModelProvider,
  Server,
} from '../types';

const STORAGE_KEY = 'comfy_canvas_board_v2';
const RESULT_LEFT = 340;
const GROUP_HEIGHT = 470;

const SAMPLE_PROMPTS = [
  '赛博朋克雨夜霓虹城市，电影感，超广角',
  '一只戴宇航头盔的橘猫，3D 皮克斯风格',
  '国风山水，晨雾，水墨留白，远山飞鸟',
  '未来主义咖啡店产品海报，柔和自然光',
];

const SIZE_OPTIONS = [
  { value: '1024x1024', label: '1:1 · 1024×1024' },
  { value: '1280x720', label: '16:9 · 1280×720' },
  { value: '720x1280', label: '9:16 · 720×1280' },
  { value: '1536x1024', label: '3:2 · 1536×1024' },
  { value: '1024x1536', label: '2:3 · 1024×1536' },
];

interface CanvasItem {
  id: string;
  prompt: string;
  finalPrompt?: string;
  negativePrompt?: string;
  status: 'generating' | 'done' | 'error';
  x: number;
  y: number;
  outputs: CanvasOutput[];
  error?: string;
  errorCode?: string;
  enhanceNote?: string;
  optimizedByModel?: boolean;
  providerName?: string;
  model?: string;
  serverName?: string;
  skillName?: string;
  workflowSource?: string;
  elapsedSeconds?: number;
  seed?: number;
  width: number;
  height: number;
  createdAt: number;
}

interface ViewState {
  x: number;
  y: number;
  zoom: number;
}

interface BoardSnapshot {
  items: CanvasItem[];
  view: ViewState;
}

type Toast = { type: 'info' | 'error' | 'success'; text: string };

function uid(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function loadBoard(): BoardSnapshot {
  const fallback: BoardSnapshot = { items: [], view: { x: 80, y: 60, zoom: 1 } };
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return fallback;
    const data = JSON.parse(raw) as Partial<BoardSnapshot>;
    const items = Array.isArray(data.items)
      ? data.items.map((item) =>
          item.status === 'generating'
            ? { ...item, status: 'error' as const, error: '上次生成被中断，请点击重试。' }
            : item,
        )
      : [];
    const view = data.view && typeof data.view.zoom === 'number' ? data.view : fallback.view;
    return { items, view };
  } catch {
    return fallback;
  }
}

export function CanvasPage() {
  const initial = useMemo(loadBoard, []);
  const [items, setItems] = useState<CanvasItem[]>(initial.items);
  const [view, setView] = useState<ViewState>(initial.view);
  const [providers, setProviders] = useState<ModelProvider[]>([]);
  const [servers, setServers] = useState<Server[]>([]);
  const [skills, setSkills] = useState<LocalSkillPackage[]>([]);
  const [providerId, setProviderId] = useState('');
  const [serverId, setServerId] = useState('');
  const [skillId, setSkillId] = useState('');
  const [sizeValue, setSizeValue] = useState('1024x1024');
  const [input, setInput] = useState('');
  const [optimize, setOptimize] = useState(true);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [negativePrompt, setNegativePrompt] = useState('');
  const [steps, setSteps] = useState(24);
  const [cfg, setCfg] = useState(7);
  const [seed, setSeed] = useState('');
  const [configLoading, setConfigLoading] = useState(true);
  const [connecting, setConnecting] = useState(false);
  const [toast, setToast] = useState<Toast | null>(null);
  const [previews, setPreviews] = useState<Record<string, string>>({});
  const [lightbox, setLightbox] = useState<{ item: CanvasItem; output: CanvasOutput } | null>(null);
  const [now, setNow] = useState(Date.now());
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [panning, setPanning] = useState(false);

  const viewportRef = useRef<HTMLDivElement | null>(null);
  const previewsRef = useRef<Record<string, string>>({});
  const itemsRef = useRef(items);
  const viewRef = useRef(view);
  itemsRef.current = items;
  viewRef.current = view;

  const enabledProviders = useMemo(() => providers.filter((item) => item.enabled), [providers]);
  const nativeServers = useMemo(
    () => servers.filter((item) => item.enabled && item.metadata_json?.provider_type === 'native'),
    [servers],
  );
  const workflowSkills = useMemo(
    () => skills.filter((item) => item.enabled && item.has_workflow),
    [skills],
  );
  const selectedProvider = enabledProviders.find((item) => item.id === providerId);
  const selectedServer = nativeServers.find((item) => item.id === serverId);
  const hasAnyGenerating = items.some((item) => item.status === 'generating');

  const showToast = useCallback((next: Toast) => setToast(next), []);

  const refreshConfig = useCallback(async (preferredServerId?: string) => {
    const results = await Promise.allSettled([
      api.modelProviders.list(),
      api.servers.list(),
      api.localSkills.list(),
    ]);
    if (results[0].status === 'fulfilled') {
      const list = results[0].value;
      setProviders(list);
      const enabled = list.filter((item) => item.enabled);
      setProviderId((prev) => {
        if (prev && enabled.some((item) => item.id === prev)) return prev;
        return (enabled.find((item) => item.is_default) || enabled[0])?.id || '';
      });
    }
    if (results[1].status === 'fulfilled') {
      const list = results[1].value;
      setServers(list);
      const natives = list.filter((item) => item.enabled && item.metadata_json?.provider_type === 'native');
      setServerId((prev) => {
        if (preferredServerId && natives.some((item) => item.id === preferredServerId)) return preferredServerId;
        if (prev && natives.some((item) => item.id === prev)) return prev;
        return natives[0]?.id || '';
      });
    }
    if (results[2].status === 'fulfilled') {
      const list = results[2].value.filter((item) => item.enabled && item.has_workflow);
      setSkills(results[2].value);
      setSkillId((prev) => (prev && list.some((item) => item.id === prev) ? prev : ''));
    }
    setConfigLoading(false);
  }, []);

  useEffect(() => {
    void refreshConfig();
  }, [refreshConfig]);

  // Persist board (debounced).
  useEffect(() => {
    const timer = window.setTimeout(() => {
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ items, view }));
      } catch {
        // Storage full or unavailable: canvas still works in memory.
      }
    }, 250);
    return () => window.clearTimeout(timer);
  }, [items, view]);

  useEffect(() => {
    if (!hasAnyGenerating) return;
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [hasAnyGenerating]);

  const loadPreviews = useCallback(async (outputs: CanvasOutput[]) => {
    const token = getAuthToken();
    await Promise.all(
      outputs.map(async (output) => {
        if (previewsRef.current[output.asset_id]) return;
        try {
          const response = await fetch(output.url, {
            headers: token ? { Authorization: `Bearer ${token}` } : undefined,
          });
          if (!response.ok) return;
          const blob = await response.blob();
          const url = URL.createObjectURL(blob);
          previewsRef.current[output.asset_id] = url;
          setPreviews({ ...previewsRef.current });
        } catch {
          // The direct URL remains as fallback.
        }
      }),
    );
  }, []);

  useEffect(() => {
    setNow(Date.now());
    const allOutputs = initial.items.flatMap((item) => (item.status === 'done' ? item.outputs : []));
    if (allOutputs.length) void loadPreviews(allOutputs);
  }, [initial.items, loadPreviews]);

  useEffect(() => {
    return () => {
      Object.values(previewsRef.current).forEach((url) => URL.revokeObjectURL(url));
      previewsRef.current = {};
    };
  }, []);

  useEffect(() => {
    if (!lightbox) return;
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') setLightbox(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [lightbox]);

  // Wheel: pan with two fingers / wheel, zoom with ctrl/cmd + wheel.
  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const rect = el.getBoundingClientRect();
      if (event.ctrlKey || event.metaKey) {
        const factor = Math.exp(-event.deltaY * 0.0015);
        const cx = event.clientX - rect.left;
        const cy = event.clientY - rect.top;
        setView((prev) => {
          const nextZoom = Math.min(2.6, Math.max(0.25, prev.zoom * factor));
          const wx = (cx - prev.x) / prev.zoom;
          const wy = (cy - prev.y) / prev.zoom;
          return { zoom: nextZoom, x: cx - wx * nextZoom, y: cy - wy * nextZoom };
        });
      } else {
        setView((prev) => ({ ...prev, x: prev.x - event.deltaX, y: prev.y - event.deltaY }));
      }
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, []);

  const zoomBy = (factor: number) => {
    const rect = viewportRef.current?.getBoundingClientRect();
    const cx = (rect?.width ?? 1000) / 2;
    const cy = (rect?.height ?? 640) / 2;
    setView((prev) => {
      const nextZoom = Math.min(2.6, Math.max(0.25, prev.zoom * factor));
      const wx = (cx - prev.x) / prev.zoom;
      const wy = (cy - prev.y) / prev.zoom;
      return { zoom: nextZoom, x: cx - wx * nextZoom, y: cy - wy * nextZoom };
    });
  };

  const fitView = () => {
    if (!itemsRef.current.length) {
      setView({ x: 80, y: 60, zoom: 1 });
      return;
    }
    const rect = viewportRef.current?.getBoundingClientRect();
    const vw = rect?.width ?? 1200;
    const vh = rect?.height ?? 700;
    const minX = Math.min(...itemsRef.current.map((item) => item.x));
    const minY = Math.min(...itemsRef.current.map((item) => item.y));
    const maxX = Math.max(...itemsRef.current.map((item) => item.x + RESULT_LEFT + 360));
    const maxY = Math.max(...itemsRef.current.map((item) => item.y + GROUP_HEIGHT));
    const padding = 70;
    const zoom = Math.min(
      1,
      Math.max(0.25, Math.min((vw - padding * 2) / (maxX - minX), (vh - 230) / (maxY - minY))),
    );
    setView({
      zoom,
      x: (vw - (maxX - minX) * zoom) / 2 - minX * zoom,
      y: (vh - 100 - (maxY - minY) * zoom) / 2 - minY * zoom + 20,
    });
  };

  const nextPosition = () => {
    const rect = viewportRef.current?.getBoundingClientRect();
    const vw = rect?.width ?? 1280;
    const vh = rect?.height ?? 760;
    const { x, y, zoom } = viewRef.current;
    const centerX = (vw / 2 - x) / zoom;
    const centerY = ((vh - 110) / 2 - y) / zoom;
    const slots = [
      [-330, -225],
      [380, -225],
      [-330, 345],
      [380, 345],
      [-1040, -225],
      [-330, -800],
    ];
    const slot = slots[itemsRef.current.length % slots.length];
    return { x: Math.round(centerX + slot[0]), y: Math.round(centerY + slot[1]) };
  };

  const runGeneration = useCallback(
    async (options: { prompt: string; existing?: CanvasItem }) => {
      const text = options.prompt.trim();
      if (!text) return;

      const activeServerId =
        serverId ||
        nativeServers.find((item) => item.enabled)?.id ||
        '';
      if (!activeServerId) {
        showToast({ type: 'error', text: '还没有连接 ComfyUI。请先点击“一键连接本机 8188”，或在 Servers 页添加原生服务器。' });
        return;
      }

      const [width, height] = sizeValue.split('x').map((value) => Number(value));
      const parsedSeed = seed.trim() !== '' ? Number(seed) : null;
      if (parsedSeed !== null && (!Number.isFinite(parsedSeed) || parsedSeed < 0)) {
        showToast({ type: 'error', text: 'Seed 需要是非负整数，或留空随机。' });
        return;
      }

      const existing = options.existing;
      const id = existing?.id || uid('gen');
      const position = existing ? { x: existing.x, y: existing.y } : nextPosition();
      const baseItem: CanvasItem = {
        id,
        prompt: text,
        status: 'generating',
        x: position.x,
        y: position.y,
        outputs: [],
        width,
        height,
        createdAt: Date.now(),
        negativePrompt: negativePrompt.trim() || undefined,
        providerName: selectedProvider?.name,
        model: selectedProvider?.default_model,
        serverName: selectedServer?.name,
        skillName: skillId ? workflowSkills.find((item) => item.id === skillId)?.name : undefined,
      };

      if (existing) {
        setItems((prev) => prev.map((item) => (item.id === id ? baseItem : item)));
      } else {
        setItems((prev) => [...prev, baseItem]);
        setInput('');
      }
      setNow(Date.now());

      try {
        const response = await api.canvas.generate({
          prompt: text,
          negative_prompt: negativePrompt.trim(),
          provider_id: providerId || null,
          server_id: activeServerId,
          skill_id: skillId || null,
          width,
          height,
          steps,
          cfg,
          seed: parsedSeed,
          optimize_prompt: optimize && Boolean(providerId),
        });
        setItems((prev) =>
          prev.map((item) =>
            item.id === id
              ? {
                  ...item,
                  status: 'done',
                  finalPrompt: response.final_prompt,
                  negativePrompt: response.negative_prompt,
                  outputs: response.outputs,
                  enhanceNote: response.enhance_note || undefined,
                  optimizedByModel: response.optimized_by_model,
                  providerName: response.provider_name || item.providerName,
                  model: response.model || item.model,
                  serverName: response.server_name,
                  skillName: response.skill_name || undefined,
                  workflowSource: response.workflow_source,
                  elapsedSeconds: response.elapsed_seconds,
                  seed: response.seed,
                  width: response.width,
                  height: response.height,
                }
              : item,
          ),
        );
        void loadPreviews(response.outputs);
        if (response.enhance_note && !response.optimized_by_model) {
          showToast({ type: 'info', text: response.enhance_note });
        }
      } catch (error) {
        const message = error instanceof ApiError ? error.message : error instanceof Error ? error.message : '生成失败';
        const code = error instanceof ApiError ? error.code : undefined;
        setItems((prev) =>
          prev.map((item) =>
            item.id === id ? { ...item, status: 'error', error: message, errorCode: code } : item,
          ),
        );
      }
    },
    [
      cfg,
      loadPreviews,
      nativeServers,
      negativePrompt,
      optimize,
      providerId,
      seed,
      selectedProvider,
      selectedServer,
      serverId,
      showToast,
      sizeValue,
      skillId,
      steps,
      workflowSkills,
    ],
  );

  const submit = () => {
    const text = input.trim();
    if (!text) return;
    void runGeneration({ prompt: text });
  };

  const onComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  const quickConnect = async () => {
    setConnecting(true);
    setToast(null);
    try {
      const result = await api.canvas.quickConnectLocal();
      await refreshConfig(result.server.id);
      if (result.health.healthy) {
        setToast({ type: 'success', text: '已连接本机 ComfyUI 8188，可以开始生成。' });
      } else {
        setToast({
          type: 'error',
          text: `已保存本机 8188 配置，但暂时连不上 ComfyUI。请确认 ComfyUI 已启动并监听 127.0.0.1:8188。`,
        });
      }
    } catch (error) {
      setToast({ type: 'error', text: error instanceof Error ? error.message : '连接本机 ComfyUI 失败' });
    } finally {
      setConnecting(false);
    }
  };

  const removeItem = (id: string) => {
    const target = itemsRef.current.find((item) => item.id === id);
    if (target) {
      target.outputs.forEach((output) => {
        const url = previewsRef.current[output.asset_id];
        if (url) {
          URL.revokeObjectURL(url);
          delete previewsRef.current[output.asset_id];
        }
      });
      setPreviews({ ...previewsRef.current });
    }
    setItems((prev) => prev.filter((item) => item.id !== id));
  };

  const clearCanvas = () => {
    if (!itemsRef.current.length) return;
    if (!window.confirm('清空画布上的全部生成记录吗？已生成的图片文件仍保存在本地资产目录。')) return;
    Object.values(previewsRef.current).forEach((url) => URL.revokeObjectURL(url));
    previewsRef.current = {};
    setPreviews({});
    setItems([]);
  };

  const downloadOutput = async (output: CanvasOutput) => {
    try {
      const token = getAuthToken();
      const response = await fetch(output.url, {
        headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = output.filename || `${output.asset_id}.png`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      showToast({ type: 'error', text: '下载失败，请确认后端服务可访问。' });
    }
  };

  // Node group dragging.
  const dragRef = useRef<{
    id: string;
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
  } | null>(null);

  const onNodePointerDown = (event: ReactPointerEvent<HTMLDivElement>, item: CanvasItem) => {
    if ((event.target as HTMLElement).closest('button, a, input, select')) return;
    event.stopPropagation();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      id: item.id,
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      originX: item.x,
      originY: item.y,
    };
    setDraggingId(item.id);
  };

  const onNodePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const zoom = viewRef.current.zoom || 1;
    const dx = (event.clientX - drag.startX) / zoom;
    const dy = (event.clientY - drag.startY) / zoom;
    setItems((prev) =>
      prev.map((item) =>
        item.id === drag.id
          ? { ...item, x: Math.round(drag.originX + dx), y: Math.round(drag.originY + dy) }
          : item,
      ),
    );
  };

  const onNodePointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (drag && drag.pointerId === event.pointerId) {
      dragRef.current = null;
      setDraggingId(null);
    }
  };

  // Background panning.
  const panRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
  } | null>(null);

  const onCanvasPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement).closest('.canvas-group, .canvas-overlay, button, a, input, select, textarea')) {
      return;
    }
    event.currentTarget.setPointerCapture(event.pointerId);
    panRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      originX: viewRef.current.x,
      originY: viewRef.current.y,
    };
    setPanning(true);
  };

  const onCanvasPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pan = panRef.current;
    if (!pan || pan.pointerId !== event.pointerId) return;
    setView((prev) => ({
      ...prev,
      x: pan.originX + (event.clientX - pan.startX),
      y: pan.originY + (event.clientY - pan.startY),
    }));
  };

  const onCanvasPointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pan = panRef.current;
    if (pan && pan.pointerId === event.pointerId) {
      panRef.current = null;
      setPanning(false);
    }
  };

  const hasNativeServer = nativeServers.length > 0;
  const needsProvider = !configLoading && enabledProviders.length === 0;

  return (
    <div className="canvas-page">
      <div
        ref={viewportRef}
        className={`canvas-viewport ${panning ? 'panning' : ''} ${draggingId ? 'dragging-node' : ''}`}
        style={{
          backgroundPosition: `${view.x}px ${view.y}px`,
          backgroundSize: `${28 * view.zoom}px ${28 * view.zoom}px`,
        }}
        onPointerDown={onCanvasPointerDown}
        onPointerMove={onCanvasPointerMove}
        onPointerUp={onCanvasPointerUp}
        onPointerCancel={onCanvasPointerUp}
      >
        <div
          className="canvas-world"
          style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.zoom})` }}
        >
          {items.map((item) => {
            const generating = item.status === 'generating';
            const elapsed = generating ? Math.max(0, (now - item.createdAt) / 1000).toFixed(0) : null;
            return (
              <div
                key={item.id}
                className={`canvas-group ${item.status} ${draggingId === item.id ? 'is-dragging' : ''}`}
                style={{ left: item.x, top: item.y, zIndex: draggingId === item.id ? 50 : undefined }}
              >
                <svg className="canvas-connector" width="90" height="120" aria-hidden="true">
                  <defs>
                    <linearGradient id={`line-${item.id}`} x1="0" x2="1">
                      <stop offset="0%" stopColor="#5b8cff" stopOpacity="0.85" />
                      <stop offset="100%" stopColor="#a78bfa" stopOpacity="0.65" />
                    </linearGradient>
                  </defs>
                  <path
                    d="M 0 46 C 42 46, 46 72, 90 72"
                    fill="none"
                    stroke={`url(#line-${item.id})`}
                    strokeWidth="1.8"
                    strokeDasharray={generating ? '5 5' : undefined}
                    className={generating ? 'canvas-connector-flow' : ''}
                  />
                  <circle cx="90" cy="72" r="3" fill="#a78bfa" />
                </svg>

                <div
                  className="canvas-prompt-node"
                  onPointerDown={(event) => onNodePointerDown(event, item)}
                  onPointerMove={onNodePointerMove}
                  onPointerUp={onNodePointerUp}
                  onPointerCancel={onNodePointerUp}
                >
                  <div className="canvas-node-head">
                    <span className="canvas-node-tag">提示词</span>
                    <span className={`canvas-node-status ${item.status}`}>
                      {generating ? '生成中' : item.status === 'done' ? '已完成' : '失败'}
                    </span>
                  </div>
                  <p className="canvas-prompt-text">{item.finalPrompt || item.prompt}</p>
                  {item.finalPrompt && item.finalPrompt !== item.prompt && (
                    <div className="canvas-original-prompt">原文：{item.prompt}</div>
                  )}
                  <div className="canvas-prompt-meta">
                    {item.optimizedByModel ? (
                      <span className="canvas-chip accent">✦ {item.model || '模型'} 优化</span>
                    ) : (
                      <span className="canvas-chip">原始提示词</span>
                    )}
                    {item.skillName && <span className="canvas-chip">{item.skillName}</span>}
                  </div>
                  <div className="canvas-node-actions">
                    <button
                      type="button"
                      className="canvas-mini-btn"
                      title="复制提示词"
                      onClick={() => {
                        void navigator.clipboard?.writeText(item.prompt);
                        showToast({ type: 'info', text: '提示词已复制' });
                      }}
                    >
                      复制
                    </button>
                    <button
                      type="button"
                      className="canvas-mini-btn"
                      title="用相同提示词再生成一张"
                      onClick={() => void runGeneration({ prompt: item.prompt })}
                    >
                      再生成
                    </button>
                    <button
                      type="button"
                      className="canvas-mini-btn danger"
                      onClick={() => removeItem(item.id)}
                    >
                      删除
                    </button>
                  </div>
                </div>

                <div
                  className="canvas-result-node"
                  onPointerDown={(event) => onNodePointerDown(event, item)}
                  onPointerMove={onNodePointerMove}
                  onPointerUp={onNodePointerUp}
                  onPointerCancel={onNodePointerUp}
                >
                  <div className="canvas-node-head result-head">
                    <span className="canvas-node-tag result">生成结果</span>
                    <span className="canvas-result-meta">
                      {item.workflowSource === 'local_skill'
                        ? '本地 Skill'
                        : item.workflowSource === 'auto_txt2img'
                          ? '内置文生图'
                          : 'ComfyUI'}
                      {item.elapsedSeconds ? ` · ${item.elapsedSeconds}s` : ''}
                    </span>
                  </div>

                  {generating && (
                    <div className="canvas-generating">
                      <div className="canvas-generating-orb">
                        <div className="orb-core" />
                        <div className="orb-ring" />
                      </div>
                      <strong>正在生成… {elapsed}s</strong>
                      <span>
                        {selectedProvider ? `${selectedProvider.name} 优化提示词 → ` : ''}
                        ComfyUI {selectedServer?.base_url || ''}
                      </span>
                      <div className="canvas-progress-bar"><i /></div>
                    </div>
                  )}

                  {item.status === 'done' && item.outputs.map((output) => {
                    const preview = previews[output.asset_id];
                    const isVideo = output.content_type.startsWith('video/');
                    const ratio = output.width && output.height ? `${output.width} / ${output.height}` : '1 / 1';
                    return (
                      <div className="canvas-output" key={output.asset_id}>
                        {isVideo ? (
                          <video src={preview || output.url} controls playsInline />
                        ) : (
                          <button
                            type="button"
                            className="canvas-image-button"
                            style={{ aspectRatio: ratio }}
                            onClick={() => setLightbox({ item, output })}
                          >
                            {preview ? (
                              <img src={preview} alt={item.prompt} draggable={false} />
                            ) : (
                              <span className="canvas-loading-image">正在加载图片…</span>
                            )}
                            <span className="canvas-open-hint">点击放大</span>
                          </button>
                        )}
                        <div className="canvas-result-foot">
                          <div className="canvas-result-tags">
                            {item.model && <span className="canvas-chip accent">{item.model}</span>}
                            {typeof item.seed === 'number' && <span className="canvas-chip">seed {item.seed}</span>}
                            {item.width && item.height && (
                              <span className="canvas-chip">{item.width}×{item.height}</span>
                            )}
                          </div>
                          <div className="canvas-result-actions">
                            <button type="button" className="canvas-mini-btn" onClick={() => void downloadOutput(output)}>
                              下载
                            </button>
                          </div>
                        </div>
                      </div>
                    );
                  })}

                  {item.status === 'error' && (
                    <div className="canvas-error-box">
                      <div className="canvas-error-title">这次没有生成成功</div>
                      <p>{item.error}</p>
                      {item.errorCode === 'setup_required' && (
                        <Link to="/servers" className="canvas-link">去配置 ComfyUI 服务器 →</Link>
                      )}
                      <div className="canvas-node-actions">
                        <button
                          type="button"
                          className="canvas-mini-btn primary"
                          onClick={() => void runGeneration({ prompt: item.prompt, existing: item })}
                        >
                          重试
                        </button>
                        <button type="button" className="canvas-mini-btn danger" onClick={() => removeItem(item.id)}>
                          删除
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* Top-left brand + top-right status */}
        <div className="canvas-topbar canvas-overlay">
          <div className="canvas-brand">
            <span className="canvas-brand-dot" />
            <div>
              <strong>Comfy Canvas</strong>
              <small>一句话生成画布</small>
            </div>
          </div>
          <div className="canvas-status-group">
            <Link to="/settings" className={`canvas-status-pill ${selectedProvider ? 'ok' : 'warn'}`}>
              <i />
              {selectedProvider ? `${selectedProvider.name} · ${selectedProvider.default_model}` : '未接入模型'}
            </Link>
            <button
              type="button"
              className={`canvas-status-pill ${hasNativeServer ? 'ok' : 'warn'}`}
              onClick={() => {
                if (hasNativeServer) {
                  setToast({ type: 'info', text: `已配置原生 ComfyUI：${selectedServer?.base_url || nativeServers[0]?.base_url}` });
                } else {
                  void quickConnect();
                }
              }}
            >
              <i />
              {hasNativeServer ? `ComfyUI · ${selectedServer?.base_url || nativeServers[0]?.base_url}` : 'ComfyUI 未连接'}
            </button>
          </div>
        </div>

        {toast && (
          <div className={`canvas-toast canvas-overlay ${toast.type}`} role="alert">
            <span>{toast.text}</span>
            <button type="button" onClick={() => setToast(null)} aria-label="关闭提示">×</button>
          </div>
        )}

        {items.length === 0 && !configLoading && (
          <div className="canvas-empty canvas-overlay">
            <div className="canvas-empty-card">
              <div className="canvas-empty-kicker">AI × ComfyUI</div>
              <h1>一句话，把想法画出来</h1>
              <p>输入一句提示词，模型自动优化画面描述，并直接调用本机 ComfyUI 生成图片，结果会留在画布上。</p>
              <ol className="canvas-steps">
                <li className={needsProvider ? '' : 'done'}>
                  <span>1</span>
                  <div>
                    <strong>接入模型 API</strong>
                    <small>{needsProvider ? 'DeepSeek / 火山 / 百炼 / New API，可在设置里配置' : `已启用 ${selectedProvider?.name || '模型'}`}</small>
                  </div>
                  {needsProvider && <Link to="/settings" className="canvas-step-link">去设置 →</Link>}
                </li>
                <li className={hasNativeServer ? 'done' : ''}>
                  <span>2</span>
                  <div>
                    <strong>连接 ComfyUI</strong>
                    <small>{hasNativeServer ? `已配置 ${nativeServers[0]?.base_url}` : '一键连接本机默认 http://127.0.0.1:8188'}</small>
                  </div>
                  {!hasNativeServer && (
                    <button type="button" className="canvas-step-link" disabled={connecting} onClick={() => void quickConnect()}>
                      {connecting ? '连接中…' : '一键连接 →'}
                    </button>
                  )}
                </li>
                <li className="done">
                  <span>3</span>
                  <div>
                    <strong>输入一句话生成</strong>
                    <small>默认使用内置文生图工作流，自动选择本机 Checkpoint 模型</small>
                  </div>
                </li>
              </ol>
              <div className="canvas-samples">
                {SAMPLE_PROMPTS.map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    onClick={() => {
                      setInput(sample);
                      window.setTimeout(() => document.getElementById('canvas-prompt-input')?.focus(), 0);
                    }}
                  >
                    {sample}
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Bottom-left zoom controls */}
        <div className="canvas-zoom canvas-overlay">
          <button type="button" onClick={() => zoomBy(1 / 1.15)} aria-label="缩小">−</button>
          <span>{Math.round(view.zoom * 100)}%</span>
          <button type="button" onClick={() => zoomBy(1.15)} aria-label="放大">＋</button>
          <button type="button" className="wide" onClick={fitView}>适配</button>
          <button type="button" className="wide" onClick={() => setView({ x: 80, y: 60, zoom: 1 })}>1:1</button>
        </div>

        {items.length > 0 && (
          <button type="button" className="canvas-clear canvas-overlay" onClick={clearCanvas}>
            清空画布
          </button>
        )}

        {/* Bottom composer */}
        <div className="canvas-composer-wrap canvas-overlay">
          {showAdvanced && (
            <div className="canvas-advanced">
              <div className="canvas-advanced-head">
                <strong>生成参数</strong>
                <button type="button" onClick={() => setShowAdvanced(false)}>收起</button>
              </div>
              <div className="canvas-advanced-grid">
                <label>
                  负面提示词
                  <input
                    value={negativePrompt}
                    onChange={(event) => setNegativePrompt(event.target.value)}
                    placeholder="模糊、畸形、水印…"
                  />
                </label>
                <label>
                  步数 Steps
                  <input
                    type="number"
                    min={1}
                    max={150}
                    value={steps}
                    onChange={(event) => setSteps(Math.max(1, Math.min(150, Number(event.target.value) || 1)))}
                  />
                </label>
                <label>
                  CFG
                  <input
                    type="number"
                    min={0}
                    max={30}
                    step={0.5}
                    value={cfg}
                    onChange={(event) => setCfg(Math.max(0, Math.min(30, Number(event.target.value) || 0)))}
                  />
                </label>
                <label>
                  Seed（留空随机）
                  <input
                    type="number"
                    min={0}
                    value={seed}
                    onChange={(event) => setSeed(event.target.value)}
                    placeholder="随机"
                  />
                </label>
              </div>
              <div className="canvas-advanced-note">尺寸、步数、CFG、Seed 对“内置文生图”生效；选择本地 Skill 时，若 Skill 定义了参数映射也会自动注入。</div>
            </div>
          )}

          {!configLoading && !hasNativeServer && (
            <div className="canvas-composer-connect">
              <span>还没有连接 ComfyUI</span>
              <button type="button" className="canvas-mini-btn primary" disabled={connecting} onClick={() => void quickConnect()}>
                {connecting ? '连接中…' : '一键连接本机 8188'}
              </button>
              <Link to="/servers" className="canvas-link">手动配置</Link>
            </div>
          )}

          <div className="canvas-composer">
            <div className="canvas-composer-main">
              <textarea
                id="canvas-prompt-input"
                value={input}
                onChange={(event) => {
                  setInput(event.target.value);
                  const el = event.currentTarget;
                  el.style.height = 'auto';
                  el.style.height = `${Math.min(120, Math.max(28, el.scrollHeight))}px`;
                }}
                onKeyDown={onComposerKeyDown}
                placeholder="输入一句话，例如：一只戴宇航头盔的橘猫，3D 皮克斯风格，工作室灯光…"
                rows={1}
              />
              <button
                type="button"
                className="canvas-send"
                disabled={!input.trim() || !hasNativeServer}
                onClick={submit}
                title={hasNativeServer ? '生成（Enter）' : '请先连接 ComfyUI'}
              >
                <span>生成</span>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M5 12h14M13 6l6 6-6 6" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>
            </div>
            <div className="canvas-composer-options">
              <label>
                <span>模型</span>
                <select value={providerId} onChange={(event) => setProviderId(event.target.value)}>
                  <option value="">不使用模型（直接生成）</option>
                  {enabledProviders.map((provider) => (
                    <option key={provider.id} value={provider.id}>
                      {provider.name} · {provider.default_model}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>工作流</span>
                <select value={skillId} onChange={(event) => setSkillId(event.target.value)}>
                  <option value="">内置文生图（自动选模型）</option>
                  {workflowSkills.map((skill) => (
                    <option key={skill.id} value={skill.id}>
                      {skill.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>尺寸</span>
                <select value={sizeValue} onChange={(event) => setSizeValue(event.target.value)}>
                  {SIZE_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </select>
              </label>
              {nativeServers.length > 1 && (
                <label>
                  <span>ComfyUI</span>
                  <select value={serverId} onChange={(event) => setServerId(event.target.value)}>
                    {nativeServers.map((server) => (
                      <option key={server.id} value={server.id}>{server.name}</option>
                    ))}
                  </select>
                </label>
              )}
              <label className="canvas-toggle" title="用所选模型把一句话扩写成更高质量的提示词">
                <input type="checkbox" checked={optimize} onChange={(event) => setOptimize(event.target.checked)} />
                <span>模型优化提示词</span>
              </label>
              <button type="button" className={`canvas-option-btn ${showAdvanced ? 'active' : ''}`} onClick={() => setShowAdvanced((prev) => !prev)}>
                参数 {showAdvanced ? '▾' : '▴'}
              </button>
              <span className="canvas-enter-hint">Enter 发送 · Shift+Enter 换行</span>
            </div>
          </div>
        </div>
      </div>

      {lightbox && (
        <div className="canvas-lightbox" role="dialog" aria-modal="true" onClick={() => setLightbox(null)}>
          <div className="canvas-lightbox-inner" onClick={(event) => event.stopPropagation()}>
            <button type="button" className="canvas-lightbox-close" onClick={() => setLightbox(null)} aria-label="关闭">×</button>
            <div className="canvas-lightbox-media">
              <img
                src={previews[lightbox.output.asset_id] || lightbox.output.url}
                alt={lightbox.item.prompt}
              />
            </div>
            <aside className="canvas-lightbox-info">
              <div className="canvas-empty-kicker">生成结果</div>
              <h3>{lightbox.item.finalPrompt || lightbox.item.prompt}</h3>
              {lightbox.item.finalPrompt && lightbox.item.finalPrompt !== lightbox.item.prompt && (
                <p className="muted">原始提示词：{lightbox.item.prompt}</p>
              )}
              <div className="canvas-result-tags">
                {lightbox.item.model && <span className="canvas-chip accent">{lightbox.item.model}</span>}
                {typeof lightbox.item.seed === 'number' && <span className="canvas-chip">seed {lightbox.item.seed}</span>}
                <span className="canvas-chip">{lightbox.item.width}×{lightbox.item.height}</span>
                {lightbox.item.elapsedSeconds && <span className="canvas-chip">{lightbox.item.elapsedSeconds}s</span>}
              </div>
              <div className="canvas-lightbox-actions">
                <button type="button" className="canvas-mini-btn primary" onClick={() => void downloadOutput(lightbox.output)}>
                  下载原图
                </button>
                <button
                  type="button"
                  className="canvas-mini-btn"
                  onClick={() => {
                    setInput(lightbox.item.prompt);
                    setLightbox(null);
                    window.setTimeout(() => document.getElementById('canvas-prompt-input')?.focus(), 0);
                  }}
                >
                  用这个提示词继续创作
                </button>
              </div>
            </aside>
          </div>
        </div>
      )}
    </div>
  );
}