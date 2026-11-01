'use client';

import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  LiveKitRoom,
  RoomAudioRenderer,
  BarVisualizer,
  useVoiceAssistant,
  useLocalParticipant,
  useRoomContext,
} from '@livekit/components-react';
import { RoomEvent } from 'livekit-client';
import {
  Mic,
  MicOff,
  Phone,
  PhoneOff,
  Activity,
  Settings2,
  Send,
  Zap,
  RefreshCw,
  Sparkles,
  PhoneCall,
  PanelLeftClose,
  PanelLeftOpen,
  RotateCcw,
  Play,
  Pause,
  Copy,
  Check,
  Download,
  Clock,
  Volume2,
  VolumeX,
  FileText,
  X,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  Info,
  Trash2,
  AlertTriangle,
  Wrench,
  Bot,
  User,
  Sliders,
  Filter,
  Calendar,
  Search,
  Layers,
  BarChart2,
  ArrowLeft,
  ExternalLink,
} from 'lucide-react';

interface ChatMessage {
  id: string;
  sender: 'user' | 'agent' | 'system';
  text: string;
  timestamp: string;
  tool?: string;
  tool_data?: {
    name: string;
    arguments?: any;
    result?: any;
    duration_ms?: number;
  };
  isInterim?: boolean;
  audio_offset_ms?: number;
}

interface CallTurn {
  id: number;
  turn_number: number;
  speaker: 'user' | 'agent';
  transcript: string;
  stt_latency_ms?: number | null;
  llm_ttft_ms?: number | null;
  llm_latency_ms?: number | null;
  tts_turnaround_ms?: number | null;
  tts_latency_ms?: number | null;
  total_latency_ms?: number | null;
  end_to_end_latency_ms?: number | null;
  audio_offset_ms?: number | null;
  was_interrupted?: boolean;
  created_at: string;
}

interface ToolExecution {
  id: number;
  turn_number: number;
  tool_name: string;
  arguments?: string | null;
  result?: string | null;
  duration_ms?: number | null;
  success: boolean;
  created_at: string;
}

interface CallSession {
  session_id: string;
  room_name?: string;
  caller_identity?: string;
  started_at: string;
  ended_at?: string;
  deleted_at?: string | null;
  call_duration_seconds?: number;
  turn_count: number;
  error_count?: number;
  avg_turnaround_ms?: number;
  status: string;
  end_reason?: string;
  sentiment?: string;
  summary?: string;
  user_satisfaction?: string | null;
  dissatisfaction_reason?: string | null;
  resolution_status?: string | null;
  unresolved_reason?: string | null;
  error_details?: string | null;
  recording_path?: string | null;
  total_prompt_tokens?: number;
  total_completion_tokens?: number;
  stt_provider?: string;
  stt_model?: string;
  llm_provider?: string;
  llm_model?: string;
  tts_provider?: string;
  tts_model?: string;
  vad_provider?: string;
  turns?: CallTurn[];
  tools?: ToolExecution[];
  audio_url?: string;
}


// -------------------------------------------------------------
// Helper functions for parsing and previewing tool arguments & results
// -------------------------------------------------------------
function parseToolValue(val: any): any {
  if (val === undefined || val === null) return null;
  if (typeof val === 'object') return val;
  try {
    return JSON.parse(val);
  } catch {
    return val;
  }
}

function formatToolPreview(args: any): string {
  const parsed = parseToolValue(args);
  if (!parsed) return '';
  if (typeof parsed === 'object') {
    const keys = Object.keys(parsed);
    if (keys.length === 0) return '';
    return keys
      .map((k) => `${k}: ${typeof parsed[k] === 'string' ? `"${parsed[k]}"` : JSON.stringify(parsed[k])}`)
      .join(', ');
  }
  return String(parsed);
}

// -------------------------------------------------------------
// Component for Call Detail Recording Audio Player
// -------------------------------------------------------------
function RecordingPlayer({ call }: { call: CallSession | null }) {
  const [speed, setSpeed] = useState('1');
  const audioRef = useRef<HTMLAudioElement>(null);
  const audioUrl = call?.session_id ? `/api/recordings/${call.session_id}` : null;

  const changeSpeed = (val: string) => {
    setSpeed(val);
    if (audioRef.current) {
      audioRef.current.playbackRate = parseFloat(val);
    }
  };

  const handleDownload = () => {
    if (!audioUrl) return;
    const a = document.createElement('a');
    a.href = audioUrl;
    a.download = `${call?.session_id || 'recording'}.wav`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  if (!audioUrl) return null;

  return (
    <div className="recording-player">
      <audio
        ref={audioRef}
        controls
        preload="metadata"
        src={audioUrl}
      />
      <label>
        Speed{' '}
        <select value={speed} onChange={(e) => changeSpeed(e.target.value)}>
          <option value="0.75">0.75×</option>
          <option value="1">1×</option>
          <option value="1.25">1.25×</option>
          <option value="1.5">1.5×</option>
          <option value="2">2×</option>
        </select>
      </label>
      <button className="icon-btn" onClick={handleDownload} title="Download recording WAV">
        <Download size={16} />
      </button>
    </div>
  );
}

export default function VocalisApp() {
  const [activeTab, setActiveTab] = useState<'console' | 'history' | 'telemetry' | 'settings'>('console');
  const [inCall, setInCall] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [serverUrl, setServerUrl] = useState<string>('ws://127.0.0.1:7880');
  const [roomName, setRoomName] = useState<string>('voice-agent-room');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [callStartedAt, setCallStartedAt] = useState<number | null>(null);
  const [callDurationSeconds, setCallDurationSeconds] = useState<number>(0);

  // Call History & Pipecat Filter Bar State
  const [callHistory, setCallHistory] = useState<CallSession[]>([]);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [errorsOnly, setErrorsOnly] = useState<boolean>(false);
  const [showDeleted, setShowDeleted] = useState<boolean>(false);
  const [providerSearch, setProviderSearch] = useState<string>('');
  const [modelSearch, setModelSearch] = useState<string>('');
  const [startedFrom, setStartedFrom] = useState<string>('');
  const [startedTo, setStartedTo] = useState<string>('');

  // Pipecat Call Inspection / Detail View State
  const [selectedCallId, setSelectedCallId] = useState<string | null>(null);
  const [selectedCallDetails, setSelectedCallDetails] = useState<CallSession | null>(null);
  const [isLoadingCallDetails, setIsLoadingCallDetails] = useState(false);
  const [copiedSessionId, setCopiedSessionId] = useState<string | null>(null);
  const [drawerTab, setDrawerTab] = useState<'timeline' | 'metrics' | 'configuration'>('timeline');
  const [timelineFilter, setTimelineFilter] = useState<'all' | 'conversation' | 'operations' | 'errors'>('all');
  const [expandedTools, setExpandedTools] = useState<Record<string | number, boolean>>({});

  const toggleToolExpand = (id: string | number) => {
    setExpandedTools((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const openCallInspection = async (sessionId: string) => {
    setSelectedCallId(sessionId);
    setIsLoadingCallDetails(true);
    setDrawerTab('timeline');
    setTimelineFilter('all');
    setExpandedTools({});

    try {
      const res = await fetch(`/api/calls/${sessionId}`);
      const data = await res.json();
      if (data.call) {
        setSelectedCallDetails(data.call);
      } else {
        const cached = callHistory.find((c) => c.session_id === sessionId);
        setSelectedCallDetails(cached || null);
      }
    } catch (e) {
      console.error('Failed to fetch call details:', e);
      const cached = callHistory.find((c) => c.session_id === sessionId);
      setSelectedCallDetails(cached || null);
    } finally {
      setIsLoadingCallDetails(false);
    }
  };

  const closeCallInspection = () => {
    setSelectedCallId(null);
    setSelectedCallDetails(null);
  };

  const handleCopySessionId = (id: string, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    navigator.clipboard.writeText(id);
    setCopiedSessionId(id);
    setTimeout(() => setCopiedSessionId(null), 2000);
  };

  const formatCallTime = (timestamp?: string) => {
    if (!timestamp) return '—';
    try {
      const d = new Date(timestamp);
      return d.toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
        second: '2-digit',
        hour12: true,
      }).replace(',', ' ·');
    } catch {
      return timestamp;
    }
  };

  const formatDurationDisplay = (seconds?: number) => {
    if (seconds === undefined || seconds === null || isNaN(seconds)) return '0:00';
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
  };

  const formatTimeCounter = (sec: number) => {
    if (isNaN(sec)) return '00:00';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  };

  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const startCallInFlightRef = useRef(false);

  const handleToggleSidebar = () => {
    if (typeof window !== 'undefined' && window.innerWidth <= 768) {
      setMobileMenuOpen((prev) => !prev);
    } else {
      setSidebarCollapsed((prev) => !prev);
    }
  };

  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'init-sys',
      sender: 'system',
      text: 'Voice engine online on ws://127.0.0.1:7880. Ready to begin voice session.',
      timestamp: 'STANDBY',
    },
  ]);
  const [hasSessionStarted, setHasSessionStarted] = useState(false);

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      const tabParam = params.get('tab') as 'console' | 'history' | 'telemetry' | 'settings' | null;
      if (tabParam && ['console', 'history', 'telemetry', 'settings'].includes(tabParam)) {
        setActiveTab(tabParam);
      }
    }

    setMessages((prev) =>
      prev.map((m) =>
        m.id === 'init-sys'
          ? { ...m, timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }
          : m
      )
    );
    loadCallHistory();
  }, []);

  const upsertMessage = (
    sender: 'user' | 'agent' | 'system',
    text: string,
    tool?: string,
    id?: string,
    isInterim?: boolean,
    toolData?: any
  ) => {
    setMessages((prev) => {
      // 1. If an ID is provided and exists in prev, update it in-place
      if (id) {
        const idx = prev.findIndex((m) => m.id === id);
        if (idx !== -1) {
          const updated = [...prev];
          updated[idx] = {
            ...updated[idx],
            text,
            tool: tool || updated[idx].tool,
            tool_data: toolData || updated[idx].tool_data,
            isInterim,
          };
          return updated;
        }
      }

      // 2. Prevent consecutive exact duplicate messages from the same sender
      const last = prev[prev.length - 1];
      if (last && last.sender === sender && last.text.trim() === text.trim() && !tool) {
        return prev;
      }

      // 3. Append new message
      const msgId = id || Math.random().toString(36).substring(7);
      const timestamp = new Date().toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
      return [
        ...prev,
        {
          id: msgId,
          sender,
          text,
          timestamp,
          tool,
          tool_data: toolData,
          isInterim,
        },
      ];
    });
  };

  const addMessage = (sender: 'user' | 'agent' | 'system', text: string, tool?: string, toolData?: any) => {
    upsertMessage(sender, text, tool, undefined, false, toolData);
  };

  const loadCallHistory = useCallback(async () => {
    setIsLoadingHistory(true);
    try {
      const params = new URLSearchParams();
      if (showDeleted) params.set('deleted', 'true');
      if (statusFilter) params.set('status', statusFilter);
      if (errorsOnly) params.set('has_errors', 'true');
      if (providerSearch.trim()) params.set('provider', providerSearch.trim());
      if (modelSearch.trim()) params.set('model', modelSearch.trim());
      if (startedFrom) params.set('started_from', startedFrom);
      if (startedTo) params.set('started_to', startedTo);

      const res = await fetch(`/api/calls?${params.toString()}`);
      const data = await res.json();
      if (data.calls) {
        setCallHistory(data.calls);
      }
    } catch (e) {
      console.error('Failed to load call history:', e);
    } finally {
      setIsLoadingHistory(false);
    }
  }, [showDeleted, statusFilter, errorsOnly, providerSearch, modelSearch, startedFrom, startedTo]);

  useEffect(() => {
    if (activeTab === 'history') {
      loadCallHistory();
    }
  }, [activeTab, loadCallHistory]);

  const handleDeleteCall = async (sessionId: string, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    try {
      const res = await fetch(`/api/calls/${sessionId}`, { method: 'DELETE' });
      if (res.ok) {
        loadCallHistory();
        if (selectedCallId === sessionId) {
          setSelectedCallDetails((prev) => prev ? { ...prev, deleted_at: new Date().toISOString() } : null);
        }
      }
    } catch (err) {
      console.error('Failed to delete call:', err);
    }
  };

  const handleRestoreCall = async (sessionId: string, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    try {
      const res = await fetch(`/api/calls/${sessionId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'restore' }),
      });
      if (res.ok) {
        loadCallHistory();
        if (selectedCallId === sessionId) {
          setSelectedCallDetails((prev) => prev ? { ...prev, deleted_at: null } : null);
        }
      }
    } catch (err) {
      console.error('Failed to restore call:', err);
    }
  };

  // Root timer: tracks call duration persistently even across tab switches
  useEffect(() => {
    if (!inCall || !callStartedAt) return;
    const interval = setInterval(() => {
      setCallDurationSeconds(Math.floor((Date.now() - callStartedAt) / 1000));
    }, 1000);
    return () => clearInterval(interval);
  }, [inCall, callStartedAt]);

  const handleStartCall = async () => {
    if (startCallInFlightRef.current) return;
    startCallInFlightRef.current = true;
    setIsLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/token?room=${encodeURIComponent(roomName)}`);
      const data = await res.json();

      if (!res.ok || data.error) {
        throw new Error(data.error || 'Failed to mint LiveKit access token');
      }

      setToken(data.token);
      if (data.url) {
        setServerUrl(data.url);
      }
      setHasSessionStarted(true);
      setInCall(true);
      setCallStartedAt(Date.now());
      setCallDurationSeconds(0);
      upsertMessage('system', `Established WebRTC voice channel in room "${roomName}"`);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Connection failed';
      setError(msg);
      upsertMessage('system', `Error: ${msg}`);
    } finally {
      startCallInFlightRef.current = false;
      setIsLoading(false);
    }
  };

  const handleEndCall = () => {
    if (!inCall) return;
    setInCall(false);
    if (callStartedAt) {
      setCallDurationSeconds(Math.floor((Date.now() - callStartedAt) / 1000));
    }
    upsertMessage('system', 'Voice session ended');
    loadCallHistory();
  };

  const handleResetSession = () => {
    setInCall(false);
    setToken(null);
    setHasSessionStarted(false);
    setCallStartedAt(null);
    setCallDurationSeconds(0);
    setMessages([
      {
        id: 'init-sys',
        sender: 'system',
        text: 'Voice engine online on ws://127.0.0.1:7880. Ready to begin voice session.',
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      },
    ]);
  };

  const [pendingPrompt, setPendingPrompt] = useState<string | null>(null);

  const handleSendPrompt = (promptText: string) => {
    setHasSessionStarted(true);
    if (inCall) {
      upsertMessage('user', promptText);
      window.dispatchEvent(new CustomEvent('vocalis-send-prompt', { detail: promptText }));
    } else {
      setPendingPrompt(promptText);
      handleStartCall();
    }
  };

  const averageTurnaround = getAverageTurnaround(callHistory);
  const pipelineMetrics = getPipelineMetrics(callHistory);

  return (
    <div className="vocalis-shell">
      {/* Mobile Drawer Backdrop */}
      {mobileMenuOpen && (
        <button
          type="button"
          className="sidebar-backdrop"
          onClick={() => setMobileMenuOpen(false)}
          aria-label="Close navigation"
        />
      )}

      {/* ----------------------------------------------------
          VOCALIS CLEAN MINIMAL SIDEBAR
          ---------------------------------------------------- */}
      <aside aria-label="Primary navigation" className={`vocalis-sidebar ${sidebarCollapsed ? 'collapsed' : ''} ${mobileMenuOpen ? 'mobile-open' : ''}`}>
        <div className="sidebar-header">
          {/* Logo & Brand */}
          <div className="sidebar-brand-row">
            <div className="sidebar-brand">
              <div className="brand-dot-logo">
                <Sparkles size={15} />
              </div>
              <span className="brand-name">Vocalis</span>
            </div>
          </div>

          {/* Main Navigation */}
          <nav className="sidebar-nav" aria-label="Workspace">
            <div className="nav-group">
              <div className="nav-group-title">AGENT</div>
              <button
                onClick={() => {
                  setActiveTab('console');
                  setMobileMenuOpen(false);
                }}
                className={`nav-item-btn ${activeTab === 'console' ? 'active' : ''}`}
                aria-current={activeTab === 'console' ? 'page' : undefined}
              >
                <div className="nav-item-content">
                  <Mic size={16} />
                  <span>Voice Console</span>
                </div>
                {inCall && <span className="status-dot-pulse" />}
              </button>
            </div>

            <div className="nav-group">
              <div className="nav-group-title">DATA & LOGS</div>
              <button
                onClick={() => {
                  setActiveTab('history');
                  loadCallHistory();
                  setMobileMenuOpen(false);
                }}
                className={`nav-item-btn ${activeTab === 'history' ? 'active' : ''}`}
                aria-current={activeTab === 'history' ? 'page' : undefined}
              >
                <div className="nav-item-content">
                  <PhoneCall size={16} />
                  <span>Call History</span>
                </div>
              </button>
            </div>

            <div className="nav-group">
              <div className="nav-group-title">MONITOR & CONFIG</div>
              <button
                onClick={() => {
                  setActiveTab('telemetry');
                  setMobileMenuOpen(false);
                }}
                className={`nav-item-btn ${activeTab === 'telemetry' ? 'active' : ''}`}
                aria-current={activeTab === 'telemetry' ? 'page' : undefined}
              >
                <div className="nav-item-content">
                  <Activity size={16} />
                  <span>Telemetry</span>
                </div>
              </button>

              <button
                onClick={() => {
                  setActiveTab('settings');
                  setMobileMenuOpen(false);
                }}
                className={`nav-item-btn ${activeTab === 'settings' ? 'active' : ''}`}
                aria-current={activeTab === 'settings' ? 'page' : undefined}
              >
                <div className="nav-item-content">
                  <Settings2 size={16} />
                  <span>Settings</span>
                </div>
              </button>
            </div>
          </nav>
        </div>

      </aside>

      {/* ----------------------------------------------------
          MAIN CONTENT CANVAS
          ---------------------------------------------------- */}
      <main className="vocalis-canvas">
        {/* Top App Bar */}
        <header className="canvas-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <button
              onClick={handleToggleSidebar}
              className="canvas-toggle-btn"
              aria-label={sidebarCollapsed ? 'Open sidebar' : 'Collapse sidebar'}
              title={sidebarCollapsed ? 'Open sidebar' : 'Collapse sidebar'}
              aria-expanded={!sidebarCollapsed}
            >
              {sidebarCollapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
            </button>

            <div className="header-breadcrumb">
              <Sparkles size={14} color="var(--color-accent)" />
              <span>
                {activeTab === 'console' && 'Voice Console'}
                {activeTab === 'history' && 'Call History'}
                {activeTab === 'telemetry' && 'Pipeline Telemetry'}
                {activeTab === 'settings' && 'Engine Settings'}
              </span>
            </div>
          </div>

          <div className={`header-status-pill ${inCall ? 'live' : ''}`}>
            <span className="status-dot-pulse" style={{ backgroundColor: inCall ? 'var(--color-emerald)' : 'var(--text-quaternary)' }} />
            <span>{inCall ? `Connected · ${roomName}` : 'Standby'}</span>
          </div>
        </header>

        {/* View Router */}
        <div className={`canvas-body-scroll ${activeTab === 'console' ? 'canvas-console-mode' : ''}`}>
          {error && (
            <div
              style={{
                maxWidth: '820px',
                width: '100%',
                margin: '0 auto 20px',
                padding: '10px 16px',
                borderRadius: 'var(--radius-sm)',
                backgroundColor: 'var(--color-rose-subtle)',
                border: '1px solid var(--color-rose-border)',
                color: 'var(--color-rose)',
                fontSize: '0.825rem',
                fontFamily: 'var(--font-mono)',
              }}
            >
              {error}
            </div>
          )}

          {/* ====================================================
              VIEW 1: VOICE CONSOLE (Apple-like Voice Sandbox)
              ==================================================== */}
          {/* ====================================================
              VIEW 1: VOICE CONSOLE (Pipecat Live Voice Playground)
              ==================================================== */}
          {activeTab === 'console' && (
            <main className="page-stage main-stage">
              {hasSessionStarted && token ? (
                <LiveKitRoom
                  token={token}
                  serverUrl={serverUrl}
                  connect={inCall}
                  audio={true}
                  video={false}
                  onDisconnected={handleEndCall}
                  style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column' }}
                >
                  <RoomAudioRenderer />
                  <PlaygroundLiveStage
                    inCall={inCall}
                    isLoading={isLoading}
                    onStartCall={handleStartCall}
                    onEndCall={handleEndCall}
                    onNewMessage={upsertMessage}
                    onResetSession={handleResetSession}
                    messages={messages}
                    pendingPrompt={pendingPrompt}
                    onClearPendingPrompt={() => setPendingPrompt(null)}
                    roomName={roomName}
                    error={error}
                    durationSeconds={callDurationSeconds}
                    onViewDetails={() => {
                      if (callHistory.length > 0) {
                        openCallInspection(callHistory[0].session_id);
                        setActiveTab('history');
                      }
                    }}
                  />
                </LiveKitRoom>
              ) : (
                <PlaygroundStandbyStage
                  isLoading={isLoading}
                  onStartCall={handleStartCall}
                  onSendPrompt={handleSendPrompt}
                  error={error}
                />
              )}
            </main>
          )}

          {/* ====================================================
              VIEW 2: CALL HISTORY (Pipecat & Retell Advanced Call Logs)
              ==================================================== */}
          {activeTab === 'history' && !selectedCallId && (
            <main className="page-stage scroll-page">
              <div className="page-heading">
                <div>
                  <div className="eyebrow">Analysis</div>
                  <h1>Calls</h1>
                  <p>Immutable call records, recordings, latency, tools, and diagnostics.</p>
                </div>
                <button
                  onClick={loadCallHistory}
                  disabled={isLoadingHistory}
                  className="secondary-button"
                  title="Refresh calls"
                >
                  <RefreshCw size={13} className={isLoadingHistory ? 'animate-spin' : ''} />
                  <span>Refresh</span>
                </button>
              </div>

              {/* Pipecat Filter Bar */}
              <div className="filter-bar">
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  aria-label="Filter by status"
                >
                  <option value="">All statuses</option>
                  <option value="ended">Completed</option>
                  <option value="in-progress">In-progress</option>
                  <option value="error">Error</option>
                </select>

                <label className="filter-checkbox-label">
                  <input
                    type="checkbox"
                    checked={errorsOnly}
                    onChange={(e) => setErrorsOnly(e.target.checked)}
                  />
                  <span>Has errors</span>
                </label>

                <label className="filter-checkbox-label">
                  <input
                    type="checkbox"
                    checked={showDeleted}
                    onChange={(e) => setShowDeleted(e.target.checked)}
                  />
                  <span>Deleted calls</span>
                </label>

                <input
                  value={providerSearch}
                  onChange={(e) => setProviderSearch(e.target.value)}
                  placeholder="Provider"
                  aria-label="Filter by provider"
                />

                <input
                  value={modelSearch}
                  onChange={(e) => setModelSearch(e.target.value)}
                  placeholder="Model"
                  aria-label="Filter by model"
                />

                <label className="filter-date-group">
                  <span>From</span>
                  <input
                    type="date"
                    value={startedFrom}
                    onChange={(e) => setStartedFrom(e.target.value)}
                    aria-label="Filter from date"
                  />
                </label>

                <label className="filter-date-group">
                  <span>To</span>
                  <input
                    type="date"
                    value={startedTo}
                    onChange={(e) => setStartedTo(e.target.value)}
                    aria-label="Filter to date"
                  />
                </label>

                {(statusFilter || errorsOnly || showDeleted || providerSearch || modelSearch || startedFrom || startedTo) && (
                  <button
                    onClick={() => {
                      setStatusFilter('');
                      setErrorsOnly(false);
                      setShowDeleted(false);
                      setProviderSearch('');
                      setModelSearch('');
                      setStartedFrom('');
                      setStartedTo('');
                    }}
                    className="filter-reset-btn"
                    title="Clear filters"
                  >
                    Clear
                  </button>
                )}
              </div>

              <div className="calls-table-wrap">
                <table className="calls-table">
                  <thead>
                    <tr>
                      <th>Status</th>
                      <th>Call</th>
                      <th>Started</th>
                      <th>Duration</th>
                      <th>Providers</th>
                      <th>Turns</th>
                      <th>Errors</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {callHistory.map((call) => {
                      const status = call.status || 'ended';
                      const errCount = call.error_count || 0;
                      return (
                        <tr
                          key={call.session_id}
                          onClick={() => openCallInspection(call.session_id)}
                        >
                          <td>
                            <span className={`status-pill ${status}`}>{status}</span>
                          </td>
                          <td>
                            <strong>{call.session_id}</strong>
                            <small>{call.summary || 'No summary yet'}</small>
                            <div className="table-call-badges">
                              <span className={`table-tag resolution-${(call.resolution_status || 'resolved').toLowerCase().replace(' ', '-')}`}>
                                {call.resolution_status || 'Resolved'}
                              </span>
                              {call.user_satisfaction && (
                                <span className={`table-tag sat-${call.user_satisfaction.toLowerCase()}`}>
                                  {call.user_satisfaction}
                                </span>
                              )}
                              <span className="table-tag end-reason">
                                {call.end_reason || 'active'}
                              </span>
                            </div>
                          </td>
                          <td>{formatCallTime(call.started_at)}</td>
                          <td>{formatDurationDisplay(call.call_duration_seconds)}</td>
                          <td>
                            <small>STT · {call.stt_provider || 'deepgram'}</small>
                            <small>LLM · {call.llm_provider || 'groq'}</small>
                            <small>TTS · {call.tts_provider || 'deepgram'}</small>
                          </td>
                          <td>{call.turn_count || 0}</td>
                          <td className={errCount > 0 ? 'danger-text' : ''}>
                            {errCount}
                          </td>
                          <td>
                            <button
                              className="icon-btn"
                              onClick={(e) => {
                                e.stopPropagation();
                                showDeleted ? handleRestoreCall(call.session_id, e) : handleDeleteCall(call.session_id, e);
                              }}
                              title={showDeleted ? 'Restore' : 'Delete'}
                            >
                              {showDeleted ? <RotateCcw size={15} /> : <Trash2 size={15} />}
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {!isLoadingHistory && callHistory.length === 0 && (
                  <div className="empty-page">No calls match these filters.</div>
                )}
                {isLoadingHistory && (
                  <div className="page-loading">Loading calls…</div>
                )}
              </div>
            </main>
          )}

          {/* ====================================================
              VIEW 2 DETAIL: CALL DETAIL (Exact Pipecat CallDetailPage)
              ==================================================== */}
          {activeTab === 'history' && selectedCallId && (
            <main className="page-stage call-detail scroll-page">
              <header className="call-sticky-header">
                <button
                  className="icon-btn"
                  onClick={closeCallInspection}
                  title="Back to calls"
                >
                  <ArrowLeft size={17} />
                </button>
                <div className="call-identity">
                  <div>
                    <h1>{selectedCallDetails?.session_id || selectedCallId}</h1>
                    <span className={`status-pill ${selectedCallDetails?.status || 'ended'}`}>
                      {selectedCallDetails?.status || 'ended'}
                    </span>
                  </div>
                  <p>
                    {selectedCallDetails?.started_at ? formatCallTime(selectedCallDetails.started_at) : '—'} ·{' '}
                    {formatDurationDisplay(selectedCallDetails?.call_duration_seconds)} ·{' '}
                    {selectedCallDetails?.end_reason || 'active'}
                  </p>
                  <button
                    className="copy-id"
                    onClick={(e) => handleCopySessionId(selectedCallDetails?.session_id || selectedCallId, e)}
                  >
                    {copiedSessionId === (selectedCallDetails?.session_id || selectedCallId) ? (
                      <>
                        <Check size={13} color="#10b981" /> Copied
                      </>
                    ) : (
                      <>
                        <Copy size={13} /> {selectedCallDetails?.session_id || selectedCallId}
                      </>
                    )}
                  </button>
                </div>
                <button
                  className={selectedCallDetails?.deleted_at ? 'secondary-button' : 'danger-button'}
                  onClick={() => {
                    const id = selectedCallDetails?.session_id || selectedCallId!;
                    if (selectedCallDetails?.deleted_at) {
                      handleRestoreCall(id);
                    } else {
                      handleDeleteCall(id);
                    }
                  }}
                >
                  {selectedCallDetails?.deleted_at ? <RotateCcw size={15} /> : <Trash2 size={15} />}
                  <span>{selectedCallDetails?.deleted_at ? 'Restore' : 'Delete'}</span>
                </button>
              </header>

              {/* Audio Recording Player */}
              <RecordingPlayer call={selectedCallDetails} />

              {/* Deep Call Diagnostics & Quality Intelligence Card */}
              <div className="call-diagnostics-card">
                <div className="diagnostics-header">
                  <h2>
                    <Sparkles size={16} />
                    Call Diagnostics & Outcome
                  </h2>
                  <span className={`diag-badge ${
                    selectedCallDetails?.resolution_status === 'Resolved'
                      ? 'green'
                      : selectedCallDetails?.resolution_status === 'Failed'
                      ? 'red'
                      : 'amber'
                  }`}>
                    {selectedCallDetails?.resolution_status || 'Resolved'}
                  </span>
                </div>

                {/* Factual Summary */}
                <div className="diagnostics-summary-box">
                  <strong>Summary: </strong>
                  {selectedCallDetails?.summary || 'No dialogue summary generated.'}
                </div>

                {/* 3-Column Diagnostic Metrics */}
                <div className="diagnostics-metrics-row">
                  <div className="diagnostic-metric-box">
                    <span className="metric-label">Why Call Ended</span>
                    <div className="metric-value-wrap">
                      <span className={`diag-badge ${
                        selectedCallDetails?.end_reason?.includes('error') || selectedCallDetails?.status === 'failed'
                          ? 'red'
                          : selectedCallDetails?.end_reason?.includes('end_call')
                          ? 'blue'
                          : 'gray'
                      }`}>
                        {selectedCallDetails?.end_reason || 'active'}
                      </span>
                    </div>
                  </div>

                  <div className="diagnostic-metric-box">
                    <span className="metric-label">User Satisfaction</span>
                    <div className="metric-value-wrap">
                      <span className={`diag-badge ${
                        selectedCallDetails?.user_satisfaction === 'Satisfied'
                          ? 'green'
                          : selectedCallDetails?.user_satisfaction === 'Dissatisfied'
                          ? 'red'
                          : 'gray'
                      }`}>
                        {selectedCallDetails?.user_satisfaction || selectedCallDetails?.sentiment || 'Neutral'}
                      </span>
                    </div>
                  </div>

                  <div className="diagnostic-metric-box">
                    <span className="metric-label">Resolution Status</span>
                    <div className="metric-value-wrap">
                      <span className={`diag-badge ${
                        selectedCallDetails?.resolution_status === 'Resolved'
                          ? 'green'
                          : selectedCallDetails?.resolution_status === 'Failed'
                          ? 'red'
                          : 'amber'
                      }`}>
                        {selectedCallDetails?.resolution_status || 'Resolved'}
                      </span>
                    </div>
                  </div>
                </div>

                {/* Detailed Diagnostic Callouts: Why Assistant Couldn't Help / Why User Was Dissatisfied */}
                {selectedCallDetails?.unresolved_reason && (
                  <div className="diagnostic-callout unresolved">
                    <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
                    <div>
                      <strong>Why assistant could not help:</strong>
                      {selectedCallDetails.unresolved_reason}
                    </div>
                  </div>
                )}

                {selectedCallDetails?.dissatisfaction_reason && (
                  <div className="diagnostic-callout dissatisfied">
                    <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
                    <div>
                      <strong>Why user was dissatisfied:</strong>
                      {selectedCallDetails.dissatisfaction_reason}
                    </div>
                  </div>
                )}

                {((selectedCallDetails?.error_count || 0) > 0 || selectedCallDetails?.error_details) && (
                  <div className="diagnostic-callout errors">
                    <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
                    <div>
                      <strong>Errors Encountered ({selectedCallDetails?.error_count || 1}):</strong>
                      {selectedCallDetails?.error_details || 'Runtime errors were recorded during this call session.'}
                    </div>
                  </div>
                )}
              </div>

              {/* Provider Grid */}
              <div className="provider-grid">
                <div className="provider-card">
                  <span>STT</span>
                  <strong>{selectedCallDetails?.stt_provider || 'deepgram'}</strong>
                  <small>{selectedCallDetails?.stt_model || 'nova-2'}</small>
                </div>
                <div className="provider-card">
                  <span>LLM</span>
                  <strong>{selectedCallDetails?.llm_provider || 'groq'}</strong>
                  <small>{selectedCallDetails?.llm_model || 'llama-3.3-70b'}</small>
                </div>
                <div className="provider-card">
                  <span>TTS</span>
                  <strong>{selectedCallDetails?.tts_provider || 'deepgram'}</strong>
                  <small>{selectedCallDetails?.tts_model || 'aura-asteria-en'}</small>
                </div>
              </div>

              {/* Detail Tabs */}
              <div className="detail-tabs">
                {(['timeline', 'metrics', 'configuration'] as const).map((t) => (
                  <button
                    key={t}
                    className={drawerTab === t ? 'active' : ''}
                    onClick={() => setDrawerTab(t)}
                  >
                    {t}
                  </button>
                ))}
              </div>

              {/* Tab 1: Timeline */}
              {drawerTab === 'timeline' && (
                <section>
                  <div className="timeline-filter-group">
                    {(['all', 'conversation', 'operations', 'errors'] as const).map((f) => (
                      <button
                        key={f}
                        className={`timeline-filter-btn ${timelineFilter === f ? 'active' : ''}`}
                        onClick={() => setTimelineFilter(f)}
                      >
                        {f}
                      </button>
                    ))}
                  </div>

                  <div className="timeline-list">
                    {(() => {
                      const events: Array<{
                        type: 'turn' | 'tool';
                        id: string;
                        createdAt: number;
                        turnNumber: number;
                        turn?: CallTurn;
                        tool?: ToolExecution;
                      }> = [];

                      (selectedCallDetails?.turns || []).forEach((t) => {
                        events.push({
                          type: 'turn',
                          id: `turn-${t.id || t.turn_number}`,
                          createdAt: t.created_at ? new Date(t.created_at).getTime() : 0,
                          turnNumber: t.turn_number || 0,
                          turn: t,
                        });
                      });

                      (selectedCallDetails?.tools || []).forEach((t) => {
                        events.push({
                          type: 'tool',
                          id: `tool-${t.id}`,
                          createdAt: t.created_at ? new Date(t.created_at).getTime() : 0,
                          turnNumber: t.turn_number || 0,
                          tool: t,
                        });
                      });

                      // Chronological sort: by timestamp if available, fallback to turn_number
                      events.sort((a, b) => {
                        if (a.createdAt && b.createdAt && a.createdAt !== b.createdAt) {
                          return a.createdAt - b.createdAt;
                        }
                        return a.turnNumber - b.turnNumber;
                      });

                      const filtered = events.filter((ev) => {
                        if (timelineFilter === 'conversation') return ev.type === 'turn';
                        if (timelineFilter === 'operations') return ev.type === 'tool';
                        if (timelineFilter === 'errors') {
                          if (ev.type === 'tool') return !ev.tool?.success;
                          return false;
                        }
                        return true;
                      });

                      if (filtered.length === 0) {
                        return <div className="empty-page">No timeline events recorded for this session.</div>;
                      }

                      return filtered.map((ev) => {
                        if (ev.type === 'turn' && ev.turn) {
                          const turn = ev.turn;
                          const isUser = turn.speaker === 'user';
                          return (
                            <article key={ev.id} className="timeline-item transcript-card">
                              <div className={`timeline-icon ${isUser ? 'user-avatar' : 'bot-avatar'}`}>
                                {isUser ? 'Y' : 'A'}
                              </div>
                              <div>
                                <div className="timeline-title">
                                  <span style={{ fontWeight: 650, color: 'var(--text-primary)' }}>
                                    {isUser ? 'You' : 'Assistant'}
                                  </span>{' '}
                                  {turn.created_at && (
                                    <span className="timeline-time">{new Date(turn.created_at).toLocaleTimeString()}</span>
                                  )}
                                  {turn.audio_offset_ms != null && (
                                    <em
                                      className="timeline-tag offset-tag"
                                      title={`Spoken ${(turn.audio_offset_ms / 1000).toFixed(1)}s into the call recording`}
                                    >
                                      ⏱️ {(turn.audio_offset_ms / 1000).toFixed(1)}s in
                                    </em>
                                  )}
                                  {turn.total_latency_ms != null && !isUser && (
                                    <em
                                      className="timeline-tag latency-tag"
                                      title="Turnaround latency: time from user silence to assistant voice response"
                                    >
                                      ⚡ {Math.round(turn.total_latency_ms)} ms latency
                                    </em>
                                  )}
                                </div>
                                <p>{turn.transcript}</p>
                              </div>
                            </article>
                          );
                        }

                        if (ev.type === 'tool' && ev.tool) {
                          const tool = ev.tool;
                          const expanded = expandedTools[tool.id];
                          const argPreview = formatToolPreview(tool.arguments);
                          const parsedArgs = parseToolValue(tool.arguments);
                          const parsedResult = parseToolValue(tool.result);

                          return (
                            <article key={ev.id} className="timeline-item tool-timeline-item">
                              <div className="timeline-icon tool-avatar">
                                <Wrench size={15} />
                              </div>
                              <div className="tool-timeline-content">
                                <div className="timeline-title">
                                  <span className="tool-timeline-heading">Tool Execution</span>
                                  {tool.created_at && (
                                    <span className="timeline-time">{new Date(tool.created_at).toLocaleTimeString()}</span>
                                  )}
                                  {tool.duration_ms != null && (
                                    <em className="timeline-tag latency-tag" title="Execution duration">
                                      ⚡ {Math.round(tool.duration_ms)} ms
                                    </em>
                                  )}
                                </div>
                                <div className="tool-card-box">
                                  <button
                                    type="button"
                                    className="tool-card-header"
                                    onClick={() => toggleToolExpand(tool.id)}
                                    aria-expanded={expanded}
                                  >
                                    <div className="tool-header-left">
                                      <span className="tool-chevron">
                                        {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                                      </span>
                                      <code className="tool-func-pill">{tool.tool_name}()</code>
                                      {argPreview && (
                                        <span className="tool-arg-preview" title={argPreview}>
                                          {argPreview}
                                        </span>
                                      )}
                                    </div>
                                    <div className="tool-header-right">
                                      <span className={`status-pill ${tool.success ? 'completed' : 'failed'}`}>
                                        {tool.success ? 'Success' : 'Failed'}
                                      </span>
                                      {tool.duration_ms != null && (
                                        <span className="tool-duration-badge">{Math.round(tool.duration_ms)} ms</span>
                                      )}
                                    </div>
                                  </button>
                                  {expanded && (
                                    <div className="tool-card-body">
                                      {parsedArgs != null && (
                                        <div className="tool-section">
                                          <div className="tool-section-label">Arguments</div>
                                          <pre className="tool-code-block">
                                            {typeof parsedArgs === 'object'
                                              ? JSON.stringify(parsedArgs, null, 2)
                                              : String(parsedArgs)}
                                          </pre>
                                        </div>
                                      )}
                                      {parsedResult != null && (
                                        <div className="tool-section">
                                          <div className="tool-section-label">Result</div>
                                          <pre className="tool-code-block">
                                            {typeof parsedResult === 'object'
                                              ? JSON.stringify(parsedResult, null, 2)
                                              : String(parsedResult)}
                                          </pre>
                                        </div>
                                      )}
                                    </div>
                                  )}
                                </div>
                              </div>
                            </article>
                          );
                        }

                        return null;
                      });
                    })()}
                  </div>
                </section>
              )}

              {/* Tab 2: Metrics */}
              {drawerTab === 'metrics' && (
                <section>
                  <div className="metric-grid">
                    <div>
                      <span>Duration</span>
                      <strong>{formatDurationDisplay(selectedCallDetails?.call_duration_seconds)}</strong>
                    </div>
                    <div>
                      <span>Turns</span>
                      <strong>{selectedCallDetails?.turn_count || (selectedCallDetails?.turns?.length || 0)}</strong>
                    </div>
                    <div>
                      <span>Tools</span>
                      <strong>{selectedCallDetails?.tools?.length || 0}</strong>
                    </div>
                    <div>
                      <span>Errors</span>
                      <strong className={(selectedCallDetails?.error_count || 0) > 0 ? 'danger-text' : ''}>
                        {selectedCallDetails?.error_count || 0}
                      </strong>
                    </div>
                    <div>
                      <span>Avg Turnaround</span>
                      <strong>
                        {selectedCallDetails?.avg_turnaround_ms ? `${Math.round(selectedCallDetails.avg_turnaround_ms)} ms` : '—'}
                      </strong>
                    </div>
                  </div>

                  {selectedCallDetails?.turns && selectedCallDetails.turns.length > 0 && (
                    <div className="calls-table-wrap">
                      <table className="calls-table">
                        <thead>
                          <tr>
                            <th>Turn</th>
                            <th>Speaker</th>
                            <th>Offset</th>
                            <th>STT</th>
                            <th>LLM TTFT</th>
                            <th>TTS</th>
                            <th>Total Latency</th>
                          </tr>
                        </thead>
                        <tbody>
                          {selectedCallDetails.turns.map((turn, idx) => (
                            <tr key={turn.id || idx}>
                              <td>{turn.turn_number ?? idx + 1}</td>
                              <td>
                                <span className={`status-pill ${turn.speaker === 'user' ? 'active' : 'completed'}`}>
                                  {turn.speaker}
                                </span>
                              </td>
                              <td>{turn.audio_offset_ms != null ? `${(turn.audio_offset_ms / 1000).toFixed(1)}s` : '—'}</td>
                              <td>{turn.stt_latency_ms != null ? `${Math.round(turn.stt_latency_ms)} ms` : '—'}</td>
                              <td>{turn.llm_ttft_ms != null ? `${Math.round(turn.llm_ttft_ms)} ms` : '—'}</td>
                              <td>{turn.tts_turnaround_ms != null ? `${Math.round(turn.tts_turnaround_ms)} ms` : '—'}</td>
                              <td>{turn.total_latency_ms != null ? `${Math.round(turn.total_latency_ms)} ms` : '—'}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              )}

              {/* Tab 3: Configuration */}
              {drawerTab === 'configuration' && (
                <section className="config-grid">
                  <div className="provider-grid">
                    <div className="provider-card">
                      <span>STT CONFIG</span>
                      <strong>{selectedCallDetails?.stt_provider || 'deepgram'}</strong>
                      <small>Model: {selectedCallDetails?.stt_model || 'nova-2'}</small>
                    </div>
                    <div className="provider-card">
                      <span>LLM CONFIG</span>
                      <strong>{selectedCallDetails?.llm_provider || 'groq'}</strong>
                      <small>Model: {selectedCallDetails?.llm_model || 'llama-3.3-70b'}</small>
                    </div>
                    <div className="provider-card">
                      <span>TTS CONFIG</span>
                      <strong>{selectedCallDetails?.tts_provider || 'deepgram'}</strong>
                      <small>Voice: {selectedCallDetails?.tts_model || 'aura-asteria-en'}</small>
                    </div>
                  </div>
                  <pre>
                    {JSON.stringify({
                      session_id: selectedCallDetails?.session_id,
                      room_name: selectedCallDetails?.room_name,
                      caller_identity: selectedCallDetails?.caller_identity,
                      status: selectedCallDetails?.status,
                      end_reason: selectedCallDetails?.end_reason,
                      started_at: selectedCallDetails?.started_at,
                      ended_at: selectedCallDetails?.ended_at,
                      duration_seconds: selectedCallDetails?.call_duration_seconds,
                      turn_count: selectedCallDetails?.turn_count,
                      error_count: selectedCallDetails?.error_count,
                      sentiment: selectedCallDetails?.sentiment,
                      summary: selectedCallDetails?.summary,
                      providers: {
                        stt: { provider: selectedCallDetails?.stt_provider, model: selectedCallDetails?.stt_model },
                        llm: { provider: selectedCallDetails?.llm_provider, model: selectedCallDetails?.llm_model },
                        tts: { provider: selectedCallDetails?.tts_provider, model: selectedCallDetails?.tts_model },
                        vad: { provider: selectedCallDetails?.vad_provider || 'silero' }
                      }
                    }, null, 2)}
                  </pre>
                </section>
              )}
            </main>
          )}

          {/* ====================================================
              VIEW 3: TELEMETRY (Latency Waterfall & Specifications)
              ==================================================== */}
          {activeTab === 'telemetry' && (
            <div className="telemetry-content-layout">
              {/* Latency Waterfall Card */}
              <div className="telemetry-card">
                <div className="telemetry-card-header">
                  <div>
                    <h2 style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                      Average turnaround
                    </h2>
                    <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '2px' }}>
                      Across recorded calls
                    </p>
                  </div>
                  <div
                    style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: '0.95rem',
                      fontWeight: 700,
                      color: 'var(--color-emerald)',
                      backgroundColor: 'var(--color-emerald-subtle)',
                      border: '1px solid var(--color-emerald-border)',
                      padding: '4px 12px',
                      borderRadius: 'var(--radius-full)',
                    }}
                  >
                    {averageTurnaround === null ? '—' : `${Math.round(averageTurnaround)} ms`}
                  </div>
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginTop: '6px' }}>
                  {pipelineMetrics.length > 0 ? pipelineMetrics.map((item) => (
                    <div key={item.stage} className="waterfall-track-row">
                      <div className="waterfall-track-labels">
                        <span>{item.stage}</span>
                        <span style={{ color: item.color, fontWeight: 600 }}>{Math.round(item.ms)} ms avg.</span>
                      </div>
                      <div className="waterfall-bar-outer">
                        <div
                          className="waterfall-bar-inner"
                          style={{ width: `${item.pct}%`, backgroundColor: item.color }}
                        />
                      </div>
                    </div>
                  )) : (
                    <p className="telemetry-empty-state">Latency measurements will appear after calls with recorded pipeline timings.</p>
                  )}
                </div>
              </div>

              {/* Pipeline Specifications */}
              <div className="telemetry-card">
                <h3 style={{ fontSize: '0.9rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                  Configured pipeline
                </h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  {[
                    { label: 'Speech recognition', val: 'Configured by voice worker' },
                    { label: 'Language model', val: 'Configured by voice worker' },
                    { label: 'Speech synthesis', val: 'Configured by voice worker' },
                    { label: 'Voice activity detection', val: 'Configured by voice worker' },
                    { label: 'Persistence', val: 'Configured by backend' },
                    { label: 'Tools', val: 'Loaded from agent configuration' },
                  ].map((spec, i) => (
                    <div
                      key={i}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        padding: '8px 0',
                        borderBottom: i < 5 ? '1px solid var(--border-subtle)' : 'none',
                        fontSize: '0.8rem',
                      }}
                    >
                      <span style={{ color: 'var(--text-tertiary)' }}>{spec.label}</span>
                      <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 600, color: 'var(--text-primary)' }}>
                        {spec.val}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* ====================================================
              VIEW 4: SETTINGS (Minimal Engine Config)
              ==================================================== */}
          {activeTab === 'settings' && (
            <div className="settings-content-layout">
              <div className="settings-card">
                <h2 style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                  WebRTC Server & Room Configuration
                </h2>
                <div className="settings-row">
                  <label htmlFor="server-url">LiveKit WebSocket URL</label>
                  <input
                    id="server-url"
                    type="text"
                    value={serverUrl}
                    onChange={(e) => setServerUrl(e.target.value)}
                    disabled={inCall}
                    className="settings-input"
                  />
                  <span style={{ fontSize: '0.725rem', color: 'var(--text-tertiary)' }}>
                    Self-hosted LiveKit server listening port
                  </span>
                </div>

                <div className="settings-row">
                  <label htmlFor="room-name">Room Name</label>
                  <input
                    id="room-name"
                    type="text"
                    value={roomName}
                    onChange={(e) => setRoomName(e.target.value)}
                    disabled={inCall}
                    className="settings-input"
                  />
                  <span style={{ fontSize: '0.725rem', color: 'var(--text-tertiary)' }}>
                    Target WebRTC room name for voice agent dispatch
                  </span>
                </div>

                <div style={{ paddingTop: '10px', display: 'flex', justifyContent: 'flex-end' }}>
                  <button
                    onClick={() => {
                      addMessage('system', `Updated settings: Server=${serverUrl}, Room=${roomName}`);
                      setActiveTab('console');
                    }}
                    className="btn-apple-primary"
                    style={{ height: '38px', padding: '0 18px', fontSize: '0.8rem' }}
                  >
                    Return to Console
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

function getAverageTurnaround(calls: CallSession[]): number | null {
  const values = calls
    .map((call) => call.avg_turnaround_ms)
    .filter((value): value is number => typeof value === 'number' && Number.isFinite(value) && value >= 0);

  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
}

function getPipelineMetrics(calls: CallSession[]) {
  const stages = [
    { key: 'stt_latency_ms' as const, fallback: 'stt_latency_ms' as const, stage: 'Speech recognition', color: 'var(--color-accent)' },
    { key: 'llm_ttft_ms' as const, fallback: 'llm_latency_ms' as const, stage: 'Language model', color: 'var(--color-emerald)' },
    { key: 'tts_turnaround_ms' as const, fallback: 'tts_latency_ms' as const, stage: 'Speech synthesis', color: 'var(--color-amber)' },
  ];
  const metrics = stages.flatMap(({ key, fallback, stage, color }) => {
    const values = calls.flatMap((call) => call.turns ?? [])
      .map((turn) => turn[key] ?? turn[fallback])
      .filter((value): value is number => typeof value === 'number' && Number.isFinite(value) && value >= 0);

    return values.length
      ? [{ stage, color, ms: values.reduce((sum, value) => sum + value, 0) / values.length }]
      : [];
  });
  const max = Math.max(...metrics.map((metric) => metric.ms), 0);

  return metrics.map((metric) => ({
    ...metric,
    pct: max ? Math.max((metric.ms / max) * 100, 2) : 0,
  }));
}

// -------------------------------------------------------------
// Component for Standby State (Pipecat Playground Style)
// -------------------------------------------------------------
function PlaygroundStandbyStage({
  isLoading,
  onStartCall,
  onSendPrompt,
  error,
}: {
  isLoading: boolean;
  onStartCall: () => void;
  onSendPrompt: (promptText: string) => void;
  error?: string | null;
}) {
  const [textInput, setTextInput] = useState('');

  const handleSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!textInput.trim() || isLoading) return;
    const text = textInput.trim();
    setTextInput('');
    onSendPrompt(text);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', width: '100%' }}>
      {/* Pipecat Main Header */}
      <div className="main-header">
        <div>
          <div className="sidebar-title" style={{ margin: 0 }}>
            New call
          </div>
        </div>
        <div className="header-actions">
          <div className="status-indicator">
            <div className="status-dot" />
            <span>Standby</span>
          </div>
        </div>
      </div>

      {/* Pipecat Transcription Area - Empty State */}
      <div className="transcription-area">
        <div className="empty-state">
          <Mic size={48} color="#cbd5e1" strokeWidth={1} />
          <div className="empty-text">Start talking to Vocalis</div>
        </div>
      </div>

      {/* Pipecat Voice Controls Area */}
      <div className="voice-controls-area">
        <div className="interaction-row">
          <form className="text-composer" onSubmit={handleSubmit}>
            <textarea
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSubmit();
                }
              }}
              placeholder="Start voice to enable messaging"
              aria-label="Message Vocalis"
              rows={1}
            />
            <button
              type="submit"
              className="text-send-button"
              disabled={!textInput.trim() || isLoading}
              aria-label="Send message"
              title="Send message"
            >
              <Send size={18} strokeWidth={2.2} />
            </button>
          </form>

          <button
            className="mic-button"
            disabled={isLoading}
            onClick={onStartCall}
            aria-label="Start call"
            title="Start call"
          >
            {isLoading ? (
              <RefreshCw className="mic-icon animate-spin" strokeWidth={2} />
            ) : (
              <Mic className="mic-icon" strokeWidth={2} />
            )}
          </button>

          <div className="inline-call-controls">
            <button className="control-btn" disabled aria-label="Bot audio is enabled" title="Bot audio is enabled">
              <Volume2 size={18} strokeWidth={2} />
            </button>
            <button
              className="control-btn"
              disabled
              style={{ color: '#94a3b8' }}
              title="Disconnect"
            >
              <X size={18} strokeWidth={2} />
            </button>
          </div>
        </div>
        {error ? <div className="error-message">{error}</div> : null}
      </div>
    </div>
  );
}

// -------------------------------------------------------------
// Component for Live Voice Session Stage (Pipecat Playground Style)
// -------------------------------------------------------------
function PlaygroundLiveStage({
  inCall,
  isLoading,
  onStartCall,
  onEndCall,
  onNewMessage,
  onResetSession,
  messages,
  pendingPrompt,
  onClearPendingPrompt,
  roomName,
  error,
  durationSeconds = 0,
  onViewDetails,
}: {
  inCall: boolean;
  isLoading: boolean;
  onStartCall: () => void;
  onEndCall: () => void;
  onNewMessage: (
    sender: 'user' | 'agent' | 'system',
    text: string,
    tool?: string,
    id?: string,
    isInterim?: boolean,
    toolData?: any
  ) => void;
  onResetSession: () => void;
  messages: ChatMessage[];
  pendingPrompt?: string | null;
  onClearPendingPrompt?: () => void;
  roomName: string;
  error?: string | null;
  durationSeconds?: number;
  onViewDetails?: () => void;
}) {
  const { state } = useVoiceAssistant();
  const { isMicrophoneEnabled, localParticipant } = useLocalParticipant();
  const room = useRoomContext();
  const [textInput, setTextInput] = useState('');
  const [interimTranscript, setInterimTranscript] = useState<string | null>(null);
  const [expandedLiveTools, setExpandedLiveTools] = useState<Record<string, boolean>>({});
  const [agentIsThinking, setAgentIsThinking] = useState(false);
  const [liveError, setLiveError] = useState<{ category: string; message: string; details?: string } | null>(null);
  const transcriptBottomRef = useRef<HTMLDivElement>(null);

  // Auto-scroll transcript container on new messages or interim speech
  useEffect(() => {
    transcriptBottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, interimTranscript, state]);

  // Handle pending prompt from standby transition
  useEffect(() => {
    if (!room || !pendingPrompt || !inCall) return;
    const sendPending = async () => {
      try {
        const payload = new TextEncoder().encode(JSON.stringify({ text: pendingPrompt }));
        await room.localParticipant.publishData(payload, { reliable: true });
        onNewMessage('user', pendingPrompt);
        onClearPendingPrompt?.();
      } catch (err) {
        console.error('Failed to send pending prompt:', err);
      }
    };
    sendPending();
  }, [room, pendingPrompt, inCall, onNewMessage, onClearPendingPrompt]);

  // Handle prompt trigger from custom events
  useEffect(() => {
    const handlePromptEvent = async (e: Event) => {
      const customEvent = e as CustomEvent<string>;
      const text = customEvent.detail;
      if (!text || !room || !inCall) return;
      try {
        const payload = new TextEncoder().encode(JSON.stringify({ text }));
        await room.localParticipant.publishData(payload, { reliable: true });
      } catch (err) {
        console.error('Failed to send text packet:', err);
      }
    };
    window.addEventListener('vocalis-send-prompt', handlePromptEvent);
    return () => window.removeEventListener('vocalis-send-prompt', handlePromptEvent);
  }, [room, inCall]);

  // Handle live data & transcripts received from LiveKit voice engine
  useEffect(() => {
    if (!room) return;

    const handleData = (payload: Uint8Array) => {
      try {
        const text = new TextDecoder().decode(payload);
        const data = JSON.parse(text);
        if (data.type === 'agent_state') {
          if (data.state === 'thinking') {
            setAgentIsThinking(true);
          } else if (data.state === 'speaking' || data.state === 'listening') {
            setAgentIsThinking(false);
          }
        } else if (data.type === 'transcript') {
          if (data.sender === 'user') {
            if (data.is_final) {
              setInterimTranscript(null);
              onNewMessage('user', data.text, undefined, data.id);
              setAgentIsThinking(true);
            } else {
              setInterimTranscript(data.text);
            }
          } else if (data.sender === 'agent') {
            setAgentIsThinking(false);
            onNewMessage('agent', data.text, undefined, data.id, !data.is_final);
          }
        } else if (data.type === 'tool_execution') {
          setAgentIsThinking(true);
          const resultStr = typeof data.result === 'string'
            ? data.result
            : JSON.stringify(data.result, null, 2);
          onNewMessage(
            'agent',
            resultStr,
            data.name,
            undefined,
            false,
            {
              name: data.name,
              arguments: data.arguments,
              result: data.result,
            }
          );
        } else if (data.type === 'error') {
          setAgentIsThinking(false);
          const errMsg = data.error || data.details || 'An unexpected voice session error occurred';
          setLiveError({
            category: data.category || 'pipeline',
            message: errMsg,
            details: data.details,
          });
          onNewMessage('system', `Error: ${errMsg}`);
        } else if (data.text) {
          onNewMessage('agent', data.text, undefined, data.id);
        }
      } catch {
        const raw = new TextDecoder().decode(payload);
        if (raw) onNewMessage('agent', raw);
      }
    };

    room.on(RoomEvent.DataReceived, handleData);
    return () => {
      room.off(RoomEvent.DataReceived, handleData);
    };
  }, [room, onNewMessage]);

  const toggleMic = async () => {
    if (localParticipant) {
      await localParticipant.setMicrophoneEnabled(!isMicrophoneEnabled);
    }
  };

  const handleSendMessage = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!textInput.trim()) return;

    const userText = textInput.trim();
    setTextInput('');

    setAgentIsThinking(true);
    if (inCall && room) {
      onNewMessage('user', userText);
      try {
        const payload = new TextEncoder().encode(JSON.stringify({ text: userText }));
        await room.localParticipant.publishData(payload, { reliable: true });
      } catch (err) {
        console.error('Failed to send text packet:', err);
      }
    } else {
      onNewMessage('user', userText);
      onStartCall();
      window.dispatchEvent(new CustomEvent('vocalis-send-prompt', { detail: userText }));
    }
  };

  const visibleMessages = messages.filter((m) => m.sender !== 'system');
  const lastMessage = visibleMessages.length > 0 ? visibleMessages[visibleMessages.length - 1] : null;
  const isAwaitingAgent = Boolean(lastMessage && (lastMessage.sender === 'user' || Boolean(lastMessage.tool)));

  const getStateInfo = (s?: string) => {
    if (!inCall) {
      return { title: 'Standby', dotActive: false };
    }
    if (s === 'speaking') {
      return { title: 'Speaking', dotActive: true };
    }
    if (isAwaitingAgent && (agentIsThinking || s === 'thinking')) {
      return { title: 'Thinking', dotActive: true };
    }
    return {
      title: isMicrophoneEnabled ? 'Listening' : 'Muted',
      dotActive: true,
    };
  };

  const stateInfo = getStateInfo(state);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', width: '100%' }}>
      {/* Pipecat Main Header */}
      <div className="main-header">
        <div>
          <div className="sidebar-title" style={{ margin: 0 }}>
            Current call
          </div>
          <div className="active-call-strip">
            <span className={`status-pill ${inCall ? 'active' : 'ended'}`}>
              {inCall ? 'active' : 'ended'}
            </span>
            <code>{roomName}</code>
            <span className="active-call-elapsed">
              {Math.floor(durationSeconds / 60)}:{String(durationSeconds % 60).padStart(2, '0')}
            </span>
            <span className="active-provider-chips">
              <em>STT · Deepgram</em>
              <em>LLM · Groq</em>
              <em>TTS · Deepgram</em>
            </span>
          </div>
        </div>

        <div className="header-actions">
          <div className="status-indicator">
            <div
              className={`status-dot ${stateInfo.dotActive ? 'active' : ''}`}
              style={stateInfo.dotActive ? { backgroundColor: '#10b981' } : {}}
            />
            <span>{stateInfo.title}</span>
          </div>
        </div>
      </div>

      {/* Pipecat Transcription Area */}
      <div className="transcription-area">
        {/* Prominent Live Error Notification */}
        {(liveError || error) && (
          <div className="live-error-banner" role="alert">
            <div className="live-error-icon">
              <AlertTriangle size={18} />
            </div>
            <div className="live-error-content">
              <div className="live-error-title">
                {liveError?.category === 'initialization' ? 'Agent Initialization Failed' : 'Voice Pipeline Error'}
              </div>
              <div className="live-error-message">
                {liveError?.message || error}
              </div>
            </div>
            {liveError && (
              <button
                className="live-error-dismiss"
                onClick={() => setLiveError(null)}
                title="Dismiss error"
              >
                <X size={15} />
              </button>
            )}
          </div>
        )}

        {visibleMessages.length === 0 ? (
          <div className="empty-state">
            <Mic size={48} color="#cbd5e1" strokeWidth={1} />
            <div className="empty-text">Start talking to Vocalis</div>
          </div>
        ) : (
          <div className="transcript-list">
            {visibleMessages.map((item) => {
              const isTool = Boolean(item.tool);
              const isExpanded = Boolean(expandedLiveTools[item.id]);
              const isSystem = item.sender === 'system';

              return (
                <div className={`transcript-item ${isSystem ? 'system-error-item' : ''}`} key={item.id}>
                  <div
                    className={`transcript-avatar ${
                      item.sender === 'user'
                        ? 'user-avatar'
                        : isTool
                        ? 'tool-avatar'
                        : isSystem
                        ? 'system-avatar'
                        : 'bot-avatar'
                    }`}
                  >
                    {item.sender === 'user' ? (
                      <User size={18} strokeWidth={2.5} />
                    ) : isTool ? (
                      <Wrench size={16} />
                    ) : isSystem ? (
                      <AlertTriangle size={16} color="#dc2626" />
                    ) : (
                      <Bot size={18} strokeWidth={2.2} />
                    )}
                  </div>
                  <div className="transcript-message">
                    <div className="transcript-role">
                      {item.sender === 'user' ? 'You' : isTool ? 'Tool Call' : isSystem ? 'System Error' : 'Vocalis AI'}
                      {item.timestamp && <span className="transcript-time">{item.timestamp}</span>}
                    </div>

                    {isTool ? (
                      (() => {
                        const toolName = item.tool || item.tool_data?.name || 'tool';
                        const toolArgs = item.tool_data?.arguments;
                        const toolResult = item.tool_data?.result ?? item.text;
                        const argPreview = formatToolPreview(toolArgs);
                        const parsedArgs = parseToolValue(toolArgs);
                        const parsedResult = parseToolValue(toolResult);

                        return (
                          <div className="tool-card-box">
                            <button
                              type="button"
                              className="tool-card-header"
                              onClick={() =>
                                setExpandedLiveTools((prev) => ({ ...prev, [item.id]: !prev[item.id] }))
                              }
                              aria-expanded={isExpanded}
                            >
                              <div className="tool-header-left">
                                <span className="tool-chevron">
                                  {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                                </span>
                                <code className="tool-func-pill">{toolName}()</code>
                                {argPreview && (
                                  <span className="tool-arg-preview" title={argPreview}>
                                    {argPreview}
                                  </span>
                                )}
                              </div>
                              <div className="tool-header-right">
                                <span className="status-pill completed">Executed</span>
                              </div>
                            </button>
                            {isExpanded && (
                              <div className="tool-card-body">
                                {parsedArgs != null && (
                                  <div className="tool-section">
                                    <div className="tool-section-label">Arguments</div>
                                    <pre className="tool-code-block">
                                      {typeof parsedArgs === 'object'
                                        ? JSON.stringify(parsedArgs, null, 2)
                                        : String(parsedArgs)}
                                    </pre>
                                  </div>
                                )}
                                {parsedResult != null && (
                                  <div className="tool-section">
                                    <div className="tool-section-label">Result</div>
                                    <pre className="tool-code-block">
                                      {typeof parsedResult === 'object'
                                        ? JSON.stringify(parsedResult, null, 2)
                                        : String(parsedResult)}
                                    </pre>
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        );
                      })()
                    ) : (
                      <div className="transcript-text">{item.text}</div>
                    )}
                  </div>
                </div>
              );
            })}

            {/* User Interim Speech */}
            {inCall && interimTranscript && (
              <div className="transcript-item interim">
                <div className="transcript-avatar user-avatar">
                  <User size={18} strokeWidth={2.5} />
                </div>
                <div className="transcript-message">
                  <div className="transcript-role">
                    You <span className="transcript-time">speaking…</span>
                  </div>
                  <div className="transcript-text" style={{ fontStyle: 'italic', opacity: 0.85 }}>
                    {interimTranscript}
                  </div>
                </div>
              </div>
            )}

            {/* Agent Thinking Indicator */}
            {inCall && isAwaitingAgent && (agentIsThinking || state === 'thinking') && !interimTranscript && (
              <div className="transcript-item thinking">
                <div className="transcript-avatar bot-avatar">
                  <Bot size={18} strokeWidth={2.2} />
                </div>
                <div className="transcript-message">
                  <div className="transcript-role">
                    Vocalis AI <span className="transcript-time">thinking…</span>
                  </div>
                  <div className="transcript-text">
                    <span className="thinking-dots">
                      <span className="dot" /> <span className="dot" /> <span className="dot" />
                    </span>
                  </div>
                </div>
              </div>
            )}

            <div ref={transcriptBottomRef} />
          </div>
        )}
      </div>

      {/* Pipecat Voice Controls Area */}
      <div className="voice-controls-area">
        <div className="interaction-row">
          <form className="text-composer" onSubmit={handleSendMessage}>
            <textarea
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSendMessage();
                }
              }}
              placeholder={
                inCall
                  ? isMicrophoneEnabled
                    ? 'Message Vocalis…'
                    : 'Message Vocalis (microphone muted)…'
                  : 'Start voice to enable messaging'
              }
              aria-label="Message Vocalis"
              rows={1}
            />
            <button
              type="submit"
              className="text-send-button"
              disabled={!textInput.trim() || isLoading}
              aria-label="Send message"
              title="Send message"
            >
              <Send size={18} strokeWidth={2.2} />
            </button>
          </form>

          <button
            className={`mic-button ${inCall && isMicrophoneEnabled ? 'active' : ''} ${
              inCall && !isMicrophoneEnabled ? 'muted' : ''
            }`}
            disabled={isLoading}
            onClick={inCall ? toggleMic : onStartCall}
            aria-label={
              inCall
                ? isMicrophoneEnabled
                  ? 'Mute microphone'
                  : 'Unmute microphone'
                : 'Start call'
            }
            title={
              inCall
                ? isMicrophoneEnabled
                  ? 'Mute microphone'
                  : 'Unmute microphone'
                : 'Start call'
            }
          >
            {isLoading ? (
              <RefreshCw className="mic-icon animate-spin" strokeWidth={2} />
            ) : (
              <Mic className="mic-icon" strokeWidth={2} />
            )}
          </button>

          <div className="inline-call-controls">
            <button
              className="control-btn"
              disabled={!inCall}
              aria-label="Bot audio is enabled"
              title="Bot audio is enabled"
            >
              <Volume2 size={18} strokeWidth={2} />
            </button>
            <button
              className="control-btn"
              disabled={!inCall && !isLoading}
              onClick={onEndCall}
              style={{ color: inCall ? '#dc2626' : 'var(--text-tertiary)' }}
              title="Disconnect"
            >
              <X size={18} strokeWidth={2} />
            </button>
          </div>
        </div>

        {error ? <div className="error-message">{error}</div> : null}

        {!inCall && (
          <div className="post-call-actions">
            <button className="secondary-button" onClick={onViewDetails}>
              <ExternalLink size={14} /> View call details
            </button>
            <button className="secondary-button" onClick={onResetSession}>
              Start new call
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
