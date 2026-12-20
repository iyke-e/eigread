import React, { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  Crosshair,
  Eye,
  Lock,
  Minus,
  Pause,
  Play,
  Plus,
  RefreshCw,
  ScrollText,
  Settings,
  SkipBack,
  SkipForward,
  Sparkles,
  Square,
  Unlock,
  Volume2,
  X,
} from "lucide-react";
import type {
  LocalRunnerStatus,
  LoudrConfig,
  ModelPreset,
  OpenWindowItem,
  ReaderState,
  ReadingContext,
  VoiceOption,
} from "./types";

const BACKEND_URL = window.loudrDesktop?.backendUrl ?? "http://127.0.0.1:8765";
const WS_URL = window.loudrDesktop?.wsUrl ?? "ws://127.0.0.1:8765/ws";

const INITIAL_STATE: ReaderState = {
  status: "idle",
  window_title: "",
  current_sentence: "",
  sentences: [],
  sentence_index: 0,
  total_sentences: 0,
  page_count: 0,
  error: "",
  download_label: "",
  download_progress: 0,
};

const DEFAULT_CONFIG: LoudrConfig = {
  vision_provider: "ollama",
  ollama_base_url: "http://127.0.0.1:11434",
  ollama_model: "gemma4:e4b",
  lmstudio_base_url: "http://127.0.0.1:1234/v1",
  lmstudio_model: "",
  gemini_api_key: "",
  gemini_model: "gemini-2.5-flash",
  openrouter_api_key: "",
  openrouter_model: "openrouter/free",
  tts_voice: "af_heart",
  tts_speed: 1.05,
  reading_mode: "auto",
  fast_hybrid_mode: true,
  describe_images: true,
  auto_scroll: true,
  invert_scroll: true,
  scroll_notches: 6,
  max_image_width: 1100,
};

export default function App() {
  const [state, setState] = useState<ReaderState>(INITIAL_STATE);
  const [config, setConfig] = useState<LoudrConfig>(DEFAULT_CONFIG);
  const [voices, setVoices] = useState<VoiceOption[]>([]);
  const [modelPresets, setModelPresets] = useState<ModelPreset[]>([]);
  const [ollama, setOllama] = useState<LocalRunnerStatus>({ running: false, models: [] });
  const [lmstudio, setLmstudio] = useState<LocalRunnerStatus>({ running: false, models: [] });
  const [backendReady, setBackendReady] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [showWindows, setShowWindows] = useState(false);
  const [openWindows, setOpenWindows] = useState<OpenWindowItem[]>([]);
  const [lockedHwnd, setLockedHwnd] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState("");
  const wsRef = useRef<WebSocket | null>(null);
  const saveTimerRef = useRef<number | undefined>(undefined);
  const latestConfigRef = useRef<LoudrConfig>(DEFAULT_CONFIG);

  // Smoothly resize floating obsidian card when drawers open/close
  useEffect(() => {
    window.loudrDesktop?.resizeHeight(showSettings ? 615 : showWindows ? 375 : 182);
  }, [showSettings, showWindows]);

  // Connect to local Python backend (WebSocket + auto-heal on sleep/wake/disconnect)
  useEffect(() => {
    let alive = true;
    let reconnectTimer: number | undefined;
    let pollTimer: number | undefined;

    const loadInitial = async () => {
      try {
        const [cfgRes, healthRes] = await Promise.all([
          fetch(`${BACKEND_URL}/api/config`),
          fetch(`${BACKEND_URL}/api/health`),
        ]);
        if (!alive) return;
        if (cfgRes.ok) {
          const data = await cfgRes.json();
          if (data.config) {
            latestConfigRef.current = data.config;
            setConfig(data.config);
          }
          setVoices(data.voices ?? []);
          setModelPresets(data.recommended_models ?? []);
        }
        if (healthRes.ok) {
          const h = await healthRes.json();
          setBackendReady(true);
          if (h.ollama) setOllama(h.ollama);
          if (h.lmstudio) setLmstudio(h.lmstudio);
          if (h.state) setState(h.state);
        }
      } catch {
        setBackendReady(false);
      }
    };

    const connectWs = () => {
      if (!alive) return;
      const existing = wsRef.current;
      if (
        existing &&
        (existing.readyState === WebSocket.OPEN || existing.readyState === WebSocket.CONNECTING)
      ) {
        return;
      }
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        setBackendReady(true);
        loadInitial();
      };
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "state") {
            setState(msg);
          } else if (msg.type === "config" && msg.config) {
            latestConfigRef.current = msg.config;
            setConfig(msg.config);
          }
        } catch {
          // ignore malformed messages
        }
      };
      ws.onerror = () => {
        try {
          ws.close();
        } catch {
          // ignore
        }
      };
      ws.onclose = () => {
        if (wsRef.current === ws) {
          wsRef.current = null;
        }
        setBackendReady(false);
        if (alive) {
          if (reconnectTimer) clearTimeout(reconnectTimer);
          reconnectTimer = window.setTimeout(connectWs, 1500);
        }
      };
    };

    const handleWake = () => {
      loadInitial();
      const ws = wsRef.current;
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        connectWs();
      }
    };

    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        handleWake();
      }
    };

    loadInitial();
    connectWs();

    pollTimer = window.setInterval(() => {
      const ws = wsRef.current;
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        handleWake();
      }
    }, 5000);

    const offResume = window.loudrDesktop?.onResume?.(handleWake);
    document.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("focus", handleWake);
    window.addEventListener("online", handleWake);

    return () => {
      alive = false;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (pollTimer) clearInterval(pollTimer);
      offResume?.();
      document.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("focus", handleWake);
      window.removeEventListener("online", handleWake);
      wsRef.current?.close();
    };
  }, []);

  const postAction = async (path: string) => {
    setActionError("");
    try {
      const res = await fetch(`${BACKEND_URL}${path}`, { method: "POST" });
      if (!res.ok) {
        let detail = `Action failed (${res.status})`;
        try {
          const data = await res.json();
          if (data?.detail) detail = String(data.detail);
        } catch {
          // ignore
        }
        setActionError(detail);
      }
    } catch {
      setActionError("Could not reach eigRead local engine.");
    }
  };

  const refreshHealth = async () => {
    try {
      const [hRes, cRes] = await Promise.all([
        fetch(`${BACKEND_URL}/api/health`),
        fetch(`${BACKEND_URL}/api/config`),
      ]);
      if (hRes.ok) {
        const h = await hRes.json();
        if (h.ollama) setOllama(h.ollama);
        if (h.lmstudio) setLmstudio(h.lmstudio);
      }
      if (cRes.ok) {
        const c = await cRes.json();
        if (c.config) setConfig(c.config);
      }
    } catch {
      // ignore
    }
  };

  const refreshWindows = async () => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/windows`);
      if (res.ok) {
        const data = await res.json();
        setOpenWindows(data.windows ?? []);
        setLockedHwnd(data.locked_hwnd ?? null);
      }
    } catch {
      // ignore
    }
  };

  const lockWindowFromDropdown = async (hwnd: number) => {
    setShowWindows(false);
    await postAction(`/api/window/lock/${hwnd}?auto_start=true`);
  };

  const persistConfigNow = async (next: LoudrConfig) => {
    setSaving(true);
    try {
      await fetch(`${BACKEND_URL}/api/config`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(next),
      });
    } finally {
      setSaving(false);
    }
  };

  const saveConfigPatch = (patch: Partial<LoudrConfig>, debounceMs = 0) => {
    const next = { ...latestConfigRef.current, ...patch };
    latestConfigRef.current = next;
    setConfig(next);
    if (saveTimerRef.current) {
      clearTimeout(saveTimerRef.current);
      saveTimerRef.current = undefined;
    }
    if (debounceMs > 0) {
      saveTimerRef.current = window.setTimeout(() => {
        saveTimerRef.current = undefined;
        persistConfigNow(latestConfigRef.current);
      }, debounceMs);
    } else {
      persistConfigNow(next);
    }
  };

  const cycleReadingMode = () => {
    const order: ReadingContext[] = ["auto", "chat", "email", "book", "article"];
    const curIdx = order.indexOf(config.reading_mode);
    const next = order[(curIdx + 1) % order.length];
    saveConfigPatch({ reading_mode: next });
  };

  const contextChipLabel = (() => {
    const names: Record<string, string> = {
      chat: "Chat",
      email: "Email",
      book: "Book",
      article: "Web",
      general: "Smart",
    };
    if (config.reading_mode === "auto") {
      const det =
        state.detected_context && state.detected_context !== "general"
          ? names[state.detected_context]
          : null;
      return det ? `Auto·${det}` : "Auto";
    }
    return names[config.reading_mode] ?? "Auto";
  })();

  const adjustSpeed = (delta: number) => {
    const next = Math.round(Math.min(2.0, Math.max(0.5, config.tts_speed + delta)) * 100) / 100;
    if (next !== config.tts_speed) {
      saveConfigPatch({ tts_speed: next });
    }
  };

  const resetSpeed = () => {
    saveConfigPatch({ tts_speed: 1.0 });
  };

  const isReading = state.status === "reading";
  const isPaused = state.status === "paused";
  const isBusy = state.status === "analyzing" || state.status === "downloading_model";

  const progressPct =
    state.total_sentences > 0
      ? Math.min(100, Math.round(((state.sentence_index + 1) / state.total_sentences) * 100))
      : 0;

  const statusLabel = (() => {
    if (!backendReady) return "Waking AI engine...";
    if (state.picking_window) return "Click any window to lock...";
    switch (state.status) {
      case "analyzing":
        if (state.status_note) return state.status_note;
        return state.window_title
          ? `Scanning · ${state.window_title}`
          : "Reading screen with Vision AI...";
      case "downloading_model":
        return `${state.download_label || "Downloading voice"} (${Math.round(
          state.download_progress * 100
        )}%)`;
      case "reading":
        return state.window_title || "Reading aloud";
      case "paused":
        return `Paused · ${state.window_title || "eigRead"}`;
      case "error":
        return "Needs attention";
      default:
        return state.locked_window_title
          ? state.locked_window_title
          : "Pick window · Ctrl+Shift+L";
    }
  })();

  return (
    <div className={`shell ${isReading ? "is-reading" : ""}`}>
      {/* Subtle Aether ambient top sheen */}
      <div className="ambient-glow" aria-hidden="true" />

      {/* Draggable Obsidian Header */}
      <div className="topbar">
        <div className="brand">
          <div className={`logo-wrap ${isReading ? "live" : ""}`}>
            <img src="./eigread.png" alt="eigRead" className="brand-logo" />
            <span className={`status-dot dot-${backendReady ? state.status : "offline"}`} />
          </div>
          <span className="brand-wordmark">
            <span className="word-eig">eig</span>
            <span className="word-read">Read</span>
          </span>
          <button
            className={`target-btn ${state.is_locked ? "locked" : ""} ${showWindows ? "open" : ""}`}
            onClick={() => {
              const next = !showWindows;
              setShowWindows(next);
              if (next) {
                setShowSettings(false);
                refreshWindows();
              }
            }}
            title="Choose locked window (or press Ctrl+Shift+L inside any app)"
          >
            {state.is_locked && <Lock size={10} className="lock-ico" />}
            <span className="target-label">{statusLabel}</span>
            <ChevronDown size={11} className="chev-ico" />
          </button>
        </div>

        <div className="win-actions">
          <button
            className={`icon-btn ${state.picking_window ? "picking" : ""}`}
            onClick={() => {
              setShowWindows(false);
              postAction("/api/window/pick");
            }}
            title="Target picker: click here, then single-click any window to lock & read"
          >
            <Crosshair size={14} />
          </button>
          <button
            className={`icon-btn ${showSettings ? "active" : ""}`}
            onClick={() => {
              const next = !showSettings;
              setShowSettings(next);
              if (next) setShowWindows(false);
              refreshHealth();
            }}
            title="Settings"
          >
            <Settings size={14} />
          </button>
          <button
            className="icon-btn"
            onClick={() => window.loudrDesktop?.minimize()}
            title="Minimize to tray/taskbar"
          >
            <Minus size={14} />
          </button>
          <button
            className="icon-btn danger"
            onClick={() => window.loudrDesktop?.close()}
            title="Quit eigRead"
          >
            <X size={14} />
          </button>
        </div>
      </div>

      {/* Aether Frosted Transcript Stage + Acoustic Equalizer */}
      <div className="transcript-card">
        <div className="transcript-inner">
          {isReading && (
            <div className="eq-bars" aria-hidden="true">
              <span />
              <span />
              <span />
              <span />
            </div>
          )}

          <div className="transcript-copy">
            {state.picking_window ? (
              <p className="picking-text">
                Target mode active — <strong>single-click any window</strong> (PDF, Chrome,
                WhatsApp, Email) to lock &amp; read, or press <kbd>Esc</kbd>.
              </p>
            ) : actionError ? (
              <p className="error-text">{actionError}</p>
            ) : state.status === "error" ? (
              <p className="error-text">{state.error}</p>
            ) : state.status === "downloading_model" ? (
              <div className="progress-wrap">
                <div className="progress-bar">
                  <div
                    className="progress-fill"
                    style={{ width: `${Math.round(state.download_progress * 100)}%` }}
                  />
                </div>
                <span className="muted-text">First-time Kokoro-82M setup (100% local &amp; free)</span>
              </div>
            ) : state.current_sentence ? (
              <p className="sentence-text">{state.current_sentence}</p>
            ) : (
              <p className="muted-text">
                {state.locked_window_title ? (
                  <>
                    Locked on <strong>{state.locked_window_title}</strong>. Press{" "}
                    <kbd>Ctrl+Shift+L</kbd> in another app or click the crosshair to switch.
                  </>
                ) : (
                  <>
                    Press <kbd>Ctrl+Shift+L</kbd> in any PDF, browser, or chat window—or click{" "}
                    <strong>Read</strong> to begin.
                  </>
                )}
              </p>
            )}
          </div>
        </div>

        {/* Hairline luminous reading progress track */}
        <div className="mini-track">
          <div
            className={`mini-track-fill ${state.status === "analyzing" ? "indeterminate" : ""}`}
            style={{ width: state.status === "analyzing" ? "38%" : `${progressPct}%` }}
          />
        </div>
      </div>

      {/* Elevated Playback & Quick Controls */}
      <div className="controls">
        <div className="transport">
          <button
            className="ctrl-btn"
            disabled={!isReading && !isPaused}
            onClick={() => postAction("/api/read/skip/-1")}
            title="Previous sentence"
          >
            <SkipBack size={14} />
          </button>

          <button
            className={`play-btn ${isReading ? "reading" : ""}`}
            disabled={!backendReady || isBusy}
            onClick={() =>
              isReading || isPaused
                ? postAction("/api/read/pause")
                : postAction("/api/read/start")
            }
            title={isReading ? "Pause (Ctrl+Shift+R)" : "Read Screen (Ctrl+Shift+R)"}
          >
            {isReading ? <Pause size={15} /> : <Play size={15} />}
            <span>{isReading ? "Pause" : isPaused ? "Resume" : "Read"}</span>
          </button>

          <button
            className="ctrl-btn"
            disabled={state.status === "idle"}
            onClick={() => postAction("/api/read/stop")}
            title="Stop (Ctrl+Shift+S)"
          >
            <Square size={13} />
          </button>

          <button
            className="ctrl-btn"
            disabled={!isReading && !isPaused}
            onClick={() => postAction("/api/read/skip/1")}
            title="Next sentence"
          >
            <SkipForward size={14} />
          </button>
        </div>

        <div className="quick-toggles">
          <button
            className={`chip ${
              config.reading_mode !== "auto" ||
              (state.detected_context && state.detected_context !== "general")
                ? "on"
                : ""
            }`}
            onClick={cycleReadingMode}
            title="Smart Context Mode (Auto / Chat / Email / Book / Web) — click to switch"
          >
            <Sparkles size={11} className="gold-ico" />
            <span>{contextChipLabel}</span>
          </button>

          <button
            className={`chip ${config.auto_scroll ? "on" : ""}`}
            onClick={() => saveConfigPatch({ auto_scroll: !config.auto_scroll })}
            title="Auto-scroll / turn pages as eigRead reads"
          >
            <ScrollText size={12} />
            <span>Scroll</span>
          </button>

          <div
            className="speed-stepper"
            title="Adjust reading speed (click value to reset to 1.00x)"
          >
            <button
              className="step-btn"
              disabled={config.tts_speed <= 0.5}
              onClick={() => adjustSpeed(-0.1)}
              title="Decrease speed (-0.1x)"
            >
              <Minus size={11} />
            </button>
            <button className="speed-val" onClick={resetSpeed} title="Reset speed to 1.00x">
              {config.tts_speed.toFixed(2)}x
            </button>
            <button
              className="step-btn"
              disabled={config.tts_speed >= 2.0}
              onClick={() => adjustSpeed(0.1)}
              title="Increase speed (+0.1x)"
            >
              <Plus size={11} />
            </button>
          </div>
        </div>
      </div>

      {/* Open Windows Picker Drawer */}
      {showWindows && (
        <div className="windows-drawer">
          <div className="section-head">
            <span>Lock &amp; Switch Target Window</span>
            <div className="drawer-actions">
              {state.is_locked && (
                <button
                  className="mini-text-btn"
                  onClick={() => {
                    postAction("/api/window/unlock");
                    setShowWindows(false);
                  }}
                  title="Unlock window"
                >
                  <Unlock size={11} /> Unlock
                </button>
              )}
              <button className="mini-btn" onClick={refreshWindows} title="Refresh open windows">
                <RefreshCw size={12} />
              </button>
            </div>
          </div>

          <div className="window-list">
            {openWindows.length === 0 ? (
              <p className="muted-text">No open readable windows detected.</p>
            ) : (
              openWindows.map((w) => {
                const isCurrent = lockedHwnd === w.hwnd;
                return (
                  <button
                    key={w.hwnd}
                    className={`window-item ${isCurrent ? "current" : ""}`}
                    onClick={() => lockWindowFromDropdown(w.hwnd)}
                    title={w.title}
                  >
                    {isCurrent && <Lock size={11} className="lock-ico" />}
                    <span className="window-item-title">{w.title}</span>
                  </button>
                );
              })
            )}
          </div>
          <p className="hint">
            Tip: Press <code>Ctrl+Shift+L</code> inside Chrome, Brave, WhatsApp, or Adobe Reader to
            switch instantly.
          </p>
        </div>
      )}

      {/* Expandable Settings Drawer */}
      {showSettings && (
        <div className="settings">
          <div className="section-head">
            <span>
              <Eye size={13} /> Vision Engine (100% Free Options)
            </span>
            {saving && <span className="saved-tag">Saved</span>}
          </div>

          <div className="provider-tabs">
            {(["ollama", "lmstudio", "gemini", "openrouter"] as const).map((p) => (
              <button
                key={p}
                className={`tab ${config.vision_provider === p ? "active" : ""}`}
                onClick={() => saveConfigPatch({ vision_provider: p })}
              >
                {p === "ollama"
                  ? "Ollama"
                  : p === "lmstudio"
                  ? "LM Studio"
                  : p === "gemini"
                  ? "Gemini"
                  : "OpenRouter"}
              </button>
            ))}
          </div>

          {config.vision_provider === "ollama" && (
            <div className="field-group">
              <div className="ollama-status">
                <span className={`badge ${ollama.running ? "ok" : "warn"}`}>
                  {ollama.running
                    ? `Ollama Online (${ollama.models.length} models)`
                    : "Ollama Not Running"}
                </span>
                <button className="mini-btn" onClick={refreshHealth} title="Recheck Ollama">
                  <RefreshCw size={12} />
                </button>
              </div>
              <label className="field">
                <span>2026 Vision Preset (8 GB VRAM)</span>
                <select
                  value={
                    modelPresets.some((m) => m.id === config.ollama_model)
                      ? config.ollama_model
                      : "__custom__"
                  }
                  onChange={(e) => {
                    if (e.target.value !== "__custom__") {
                      saveConfigPatch({ ollama_model: e.target.value });
                    }
                  }}
                >
                  {modelPresets.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                  {!modelPresets.some((m) => m.id === config.ollama_model) && (
                    <option value="__custom__">Custom: {config.ollama_model}</option>
                  )}
                </select>
              </label>
              <label className="field">
                <span>Model Tag (editable)</span>
                <input
                  value={config.ollama_model}
                  onChange={(e) => saveConfigPatch({ ollama_model: e.target.value }, 300)}
                  placeholder="gemma4:e4b"
                />
              </label>
            </div>
          )}

          {config.vision_provider === "lmstudio" && (
            <div className="field-group">
              <div className="ollama-status">
                <span className={`badge ${lmstudio.running ? "ok" : "warn"}`}>
                  {lmstudio.running
                    ? `LM Studio Online (${lmstudio.models.length} loaded)`
                    : "LM Studio Server Offline"}
                </span>
                <button className="mini-btn" onClick={refreshHealth} title="Recheck LM Studio">
                  <RefreshCw size={12} />
                </button>
              </div>
              <label className="field">
                <span>Server URL (LM Studio / llama-server)</span>
                <input
                  value={config.lmstudio_base_url}
                  onChange={(e) => saveConfigPatch({ lmstudio_base_url: e.target.value }, 300)}
                  placeholder="http://127.0.0.1:1234/v1"
                />
              </label>
              <label className="field">
                <span>Model ID (leave blank to auto-use loaded model)</span>
                <input
                  value={config.lmstudio_model}
                  onChange={(e) => saveConfigPatch({ lmstudio_model: e.target.value }, 300)}
                  placeholder={lmstudio.models[0] || "auto-detect loaded model"}
                />
              </label>
            </div>
          )}

          {config.vision_provider === "gemini" && (
            <div className="field-group">
              <label className="field">
                <span>Google AI Studio Key (Free Tier)</span>
                <input
                  type="password"
                  value={config.gemini_api_key}
                  onChange={(e) => saveConfigPatch({ gemini_api_key: e.target.value }, 300)}
                  placeholder="AIza..."
                />
              </label>
              <label className="field">
                <span>Model</span>
                <input
                  value={config.gemini_model}
                  onChange={(e) => saveConfigPatch({ gemini_model: e.target.value }, 300)}
                />
              </label>
            </div>
          )}

          {config.vision_provider === "openrouter" && (
            <div className="field-group">
              <label className="field">
                <span>OpenRouter Key (Free Tier)</span>
                <input
                  type="password"
                  value={config.openrouter_api_key}
                  onChange={(e) => saveConfigPatch({ openrouter_api_key: e.target.value }, 300)}
                  placeholder="sk-or-..."
                />
              </label>
              <label className="field">
                <span>Model</span>
                <input
                  value={config.openrouter_model}
                  onChange={(e) => saveConfigPatch({ openrouter_model: e.target.value }, 300)}
                />
              </label>
            </div>
          )}

          <div className="section-head" style={{ marginTop: 8 }}>
            <span>
              <Volume2 size={13} /> Voice (Local Kokoro-82M) &amp; Reading Behavior
            </span>
          </div>

          <div className="grid-2">
            <label className="field">
              <span>Voice</span>
              <select
                value={config.tts_voice}
                onChange={(e) => saveConfigPatch({ tts_voice: e.target.value })}
              >
                {voices.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span>Scroll Step ({config.scroll_notches})</span>
              <input
                type="range"
                min={2}
                max={14}
                value={config.scroll_notches}
                onChange={(e) => saveConfigPatch({ scroll_notches: Number(e.target.value) }, 200)}
              />
            </label>
          </div>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={config.fast_hybrid_mode}
              onChange={(e) => saveConfigPatch({ fast_hybrid_mode: e.target.checked })}
            />
            <span>Fast Hybrid mode (instant text pickup + AI Vision for images)</span>
          </label>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={config.describe_images}
              onChange={(e) => saveConfigPatch({ describe_images: e.target.checked })}
            />
            <span>Describe diagrams, charts &amp; images inline</span>
          </label>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={config.invert_scroll}
              onChange={(e) => saveConfigPatch({ invert_scroll: e.target.checked })}
            />
            <span>Invert scroll wheel direction (for reverse/natural scroll)</span>
          </label>
        </div>
      )}
    </div>
  );
}
