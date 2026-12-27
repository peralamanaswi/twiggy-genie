import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import type { AIConnectState, AIProviderStatusCode, OperatingMode } from "../types";

const STATUS_META: Record<AIProviderStatusCode, { label: string; dot: string }> = {
  active: { label: "Active", dot: "dot-ok" },
  connected: { label: "Connected", dot: "dot-ok" },
  demo_active: { label: "Demo active", dot: "dot-ok" },
  rate_limited: { label: "Rate limited", dot: "dot-warn" },
  quota_exhausted: { label: "Quota exhausted", dot: "dot-warn" },
  temporarily_unavailable: { label: "Unavailable", dot: "dot-warn" },
  invalid_credentials: { label: "Invalid key", dot: "dot-err" },
  verification_pending: { label: "Unverified", dot: "dot-muted" },
  not_configured: { label: "Not configured", dot: "dot-muted" },
};

export function GenieAIConnectSidebar({
  state,
  onStateChange,
  onActivityRefresh,
}: {
  state: AIConnectState | null;
  onStateChange: (next: AIConnectState) => void;
  onActivityRefresh: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [provider, setProvider] = useState<"gemini" | "groq" | "openrouter">("gemini");
  const [model, setModel] = useState("gemini-3.5-flash-lite");
  const [apiKey, setApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const remoteProviders = state?.providers.filter((p) => p.name !== "demo") ?? [];
  const selectedMeta = remoteProviders.find((p) => p.name === provider);
  const availableModels = selectedMeta?.models ?? ["gemini-3.5-flash-lite"];

  const handleProviderChange = (nextProv: "gemini" | "groq" | "openrouter") => {
    setProvider(nextProv);
    const meta = remoteProviders.find((p) => p.name === nextProv);
    setModel(meta?.models[0] ?? "");
    setFeedback(null);
  };

  const handleModeChange = async (mode: OperatingMode) => {
    setFeedback(null);
    setBusy(true);
    try {
      const next = await api.setAIMode(mode);
      onStateChange(next);
      onActivityRefresh();
      setFeedback({
        kind: "ok",
        text: `Switched to ${mode === "demo" ? "Demo Mode" : mode === "byok" ? "BYOK Mode" : "Default AI Mode"}.`,
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof ApiError ? err.message : "Could not switch mode." });
    } finally {
      setBusy(false);
    }
  };

  const handleConnect = async (e: FormEvent) => {
    e.preventDefault();
    if (!apiKey.trim() || !consent || busy) return;
    setFeedback(null);
    setBusy(true);
    const keyToSend = apiKey.trim();
    // Clear raw key from React component state immediately after submitting.
    setApiKey("");
    setShowKey(false);
    try {
      const res = await api.connectAIProvider({
        provider,
        model,
        api_key: keyToSend,
        consent_test_request: true,
      });
      onStateChange(res.state);
      onActivityRefresh();
      setConsent(false);
      setFeedback({ kind: "ok", text: res.connection.message });
    } catch (err) {
      try {
        const refreshed = await api.getAIStatus();
        onStateChange(refreshed);
        onActivityRefresh();
      } catch {
        // ignore secondary refresh errors
      }
      setFeedback({
        kind: "err",
        text: err instanceof ApiError ? err.message : "Connection test failed.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnect = async (target?: "gemini" | "groq" | "openrouter") => {
    setBusy(true);
    setFeedback(null);
    try {
      const next = await api.disconnectAIProvider(target);
      onStateChange(next);
      onActivityRefresh();
      setFeedback({ kind: "ok", text: "Credentials removed from this session." });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof ApiError ? err.message : "Disconnect failed." });
    } finally {
      setBusy(false);
    }
  };

  const activeMode = state?.mode ?? "demo";
  const hasAnyByok = state?.providers.some((p) => p.source === "byok") ?? false;

  return (
    <section className="sidebar-section">
      <button type="button" className="section-toggle" onClick={() => setOpen((v) => !v)}>
        <span>🔑 Genie AI Connect</span>
        <span>{open ? "▾" : "▸"}</span>
      </button>

      {open && (
        <div className="stack" style={{ gap: 8, marginTop: 8 }}>
          <label className="field" style={{ fontSize: "0.75rem" }}>
            Operating mode
            <select
              className="select select-compact"
              value={activeMode}
              disabled={busy}
              onChange={(e) => handleModeChange(e.target.value as OperatingMode)}
            >
              <option value="demo">Demo Mode (No API key)</option>
              <option value="default">Default AI Mode (Server keys)</option>
              <option value="byok" disabled={!hasAnyByok}>
                Bring Your Own API Key {hasAnyByok ? "" : "(Connect first)"}
              </option>
            </select>
          </label>

          <form onSubmit={handleConnect} className="stack" style={{ gap: 7 }}>
            <label className="field" style={{ fontSize: "0.75rem" }}>
              Provider
              <select
                className="select select-compact"
                value={provider}
                disabled={busy}
                onChange={(e) => handleProviderChange(e.target.value as "gemini" | "groq" | "openrouter")}
              >
                <option value="gemini">Google Gemini</option>
                <option value="groq">Groq</option>
                <option value="openrouter">OpenRouter</option>
              </select>
            </label>

            <label className="field" style={{ fontSize: "0.75rem" }}>
              Model
              <select
                className="select select-compact"
                value={model}
                disabled={busy}
                onChange={(e) => setModel(e.target.value)}
              >
                {availableModels.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>

            <div className="field" style={{ fontSize: "0.75rem" }}>
              <div className="row">
                <span>API key (session only)</span>
                {selectedMeta?.key_url && (
                  <a
                    href={selectedMeta.key_url}
                    target="_blank"
                    rel="noreferrer"
                    style={{ color: "var(--accent-strong)", fontSize: "0.7rem", textDecoration: "none" }}
                  >
                    Get key ↗
                  </a>
                )}
              </div>
              <div className="key-input-wrap">
                <input
                  className="input input-compact"
                  type={showKey ? "text" : "password"}
                  autoComplete="off"
                  spellCheck={false}
                  value={apiKey}
                  disabled={busy}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder="Paste your key..."
                />
                <button
                  type="button"
                  className="btn btn-sm btn-ghost key-toggle"
                  onClick={() => setShowKey((s) => !s)}
                  title={showKey ? "Hide key" : "Show key"}
                >
                  {showKey ? "🙈" : "👁"}
                </button>
              </div>
            </div>

            <label style={{ display: "flex", gap: 6, alignItems: "flex-start", fontSize: "0.69rem", color: "var(--text-muted)" }}>
              <input
                type="checkbox"
                checked={consent}
                disabled={busy}
                onChange={(e) => setConsent(e.target.checked)}
              />
              <span>I consent to 1 minimal test call (may use my account quota/billing).</span>
            </label>

            <button
              type="submit"
              className="btn btn-sm btn-primary btn-full"
              disabled={busy || apiKey.trim().length < 10 || !consent}
            >
              {busy ? "Testing..." : "Test & Connect"}
            </button>
          </form>

          {feedback && (
            <div
              className={`badge ${feedback.kind === "ok" ? "badge-ok" : "badge-err"}`}
              style={{ borderRadius: 8, padding: "6px 8px", fontSize: "0.72rem", whiteSpace: "normal" }}
            >
              {feedback.text}
            </div>
          )}

          <div className="row" style={{ gap: 4 }}>
            {hasAnyByok && (
              <button type="button" className="btn btn-sm btn-danger" style={{ flex: 1, fontSize: "0.72rem" }} disabled={busy} onClick={() => handleDisconnect()}>
                Disconnect
              </button>
            )}
            {activeMode !== "demo" && (
              <button type="button" className="btn btn-sm" style={{ flex: 1, fontSize: "0.72rem" }} disabled={busy} onClick={() => handleModeChange("demo")}>
                Demo Mode
              </button>
            )}
          </div>

          <div style={{ fontSize: "0.68rem", color: "var(--text-muted)", lineHeight: 1.35 }}>
            Keys stay encrypted in server memory only (never saved to DB, .env, or browser storage). Cleared on logout, disconnect, or expiry.
          </div>
        </div>
      )}

      {/* Provider Status List */}
      <div className="status-list">
        <div className="status-heading">PROVIDER STATUS</div>
        {(state?.providers ?? []).map((p) => {
          const meta = STATUS_META[p.status] ?? STATUS_META.not_configured;
          return (
            <div key={p.name} className="status-row" title={p.last_error || `${p.label} · ${p.model}`}>
              <span className="status-name">
                <span className={`status-dot ${meta.dot}`} />
                {p.name === "demo" ? "Demo" : p.name === "gemini" ? "Gemini" : p.name === "groq" ? "Groq" : "OpenRouter"}
              </span>
              <span className="muted" style={{ fontSize: "0.7rem" }}>
                {meta.label}
              </span>
            </div>
          );
        })}
        {state && (
          <div className="active-chip">
            Active: <strong>{state.active_provider}</strong>
            {state.active_model && <> · {state.active_model}</>}
          </div>
        )}
      </div>
    </section>
  );
}
