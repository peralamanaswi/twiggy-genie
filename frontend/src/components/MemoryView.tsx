import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { MemoryData } from "../types";

export function MemoryView() {
  const [data, setData] = useState<MemoryData | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [cuisines, setCuisines] = useState("");
  const [disliked, setDisliked] = useState("");
  const [spice, setSpice] = useState("");
  const [minPrice, setMinPrice] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [notes, setNotes] = useState("");
  const [dismissed, setDismissed] = useState<string[]>([]);

  const hydrate = (next: MemoryData) => {
    setData(next);
    const ep = next.explicit_preferences;
    setCuisines(ep.favorite_cuisines.join(", "));
    setDisliked(ep.disliked_terms.join(", "));
    setSpice(ep.preferred_spice_level !== null ? String(ep.preferred_spice_level) : "");
    setMinPrice(ep.preferred_min_price !== null ? String(ep.preferred_min_price) : "");
    setMaxPrice(ep.preferred_max_price !== null ? String(ep.preferred_max_price) : "");
    setNotes(ep.typical_notes || "");
  };

  const load = async () => {
    setLoading(true);
    try {
      hydrate(await api.getMemory());
    } catch (err) {
      setStatus({ kind: "err", text: err instanceof ApiError ? err.message : "Failed to load memory." });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleToggle = async () => {
    if (!data) return;
    setBusy(true);
    setStatus(null);
    try {
      const next = await api.updateMemory({
        personalization_enabled: !data.explicit_preferences.personalization_enabled,
      });
      hydrate(next);
      setStatus({
        kind: "ok",
        text: next.explicit_preferences.personalization_enabled
          ? "Personalization enabled."
          : "Personalization disabled — saved preferences will not affect recommendations.",
      });
    } catch (err) {
      setStatus({ kind: "err", text: err instanceof ApiError ? err.message : "Failed to toggle personalization." });
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setStatus(null);
    try {
      const next = await api.updateMemory({
        favorite_cuisines: cuisines.split(",").map((s) => s.trim()).filter(Boolean),
        disliked_terms: disliked.split(",").map((s) => s.trim()).filter(Boolean),
        preferred_spice_level: spice === "" ? null : Number(spice),
        preferred_min_price: minPrice === "" ? null : Number(minPrice),
        preferred_max_price: maxPrice === "" ? null : Number(maxPrice),
        typical_notes: notes.trim() || null,
      });
      hydrate(next);
      setStatus({ kind: "ok", text: "Saved explicit preferences to Genie Memory." });
    } catch (err) {
      setStatus({ kind: "err", text: err instanceof ApiError ? err.message : "Failed to save memory." });
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteField = async (field: string) => {
    setBusy(true);
    setStatus(null);
    try {
      hydrate(await api.deleteMemoryField(field));
      setStatus({ kind: "ok", text: `Cleared ${field}.` });
    } catch (err) {
      setStatus({ kind: "err", text: err instanceof ApiError ? err.message : "Failed to delete preference." });
    } finally {
      setBusy(false);
    }
  };

  const handleClearAll = async () => {
    if (!window.confirm("Clear all Genie Memory preferences? Your simulated order history and mandatory diet/allergen profile will NOT be deleted.")) {
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      hydrate(await api.clearMemory());
      setStatus({ kind: "ok", text: "Personalization memory cleared. Simulated order history retained." });
    } catch (err) {
      setStatus({ kind: "err", text: err instanceof ApiError ? err.message : "Failed to clear memory." });
    } finally {
      setBusy(false);
    }
  };

  const handleApproveSuggestion = async (field: string, value: string) => {
    if (!data) return;
    setBusy(true);
    setStatus(null);
    try {
      if (field === "favorite_cuisines") {
        const merged = Array.from(new Set([...data.explicit_preferences.favorite_cuisines, value]));
        hydrate(await api.updateMemory({ favorite_cuisines: merged }));
        setStatus({ kind: "ok", text: `Approved '${value}' into favorite cuisines.` });
      }
    } catch (err) {
      setStatus({ kind: "err", text: err instanceof ApiError ? err.message : "Failed to approve suggestion." });
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <p className="muted">Loading Genie Memory...</p>;
  if (!data) return <p className="muted">Unable to load Genie Memory.</p>;

  const enabled = data.explicit_preferences.personalization_enabled;
  const visibleSuggestions = data.suggested_preferences.filter(
    (s) => !dismissed.includes(`${s.field}:${s.value}`)
  );

  return (
    <div className="stack" style={{ maxWidth: 820 }}>
      <div className="card stack">
        <div className="row wrap">
          <div>
            <h3 style={{ margin: 0 }}>Genie Memory</h3>
            <div className="muted">{data.safety_note}</div>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <span className={`badge ${enabled ? "badge-ok" : "badge-warn"}`}>
              {enabled ? "Personalization ON" : "Personalization OFF"}
            </span>
            <button className="btn btn-sm" disabled={busy} onClick={handleToggle}>
              {enabled ? "Disable" : "Enable"}
            </button>
          </div>
        </div>
        {status && (
          <div className={`badge ${status.kind === "ok" ? "badge-ok" : "badge-err"}`} style={{ borderRadius: 8, padding: "6px 10px" }}>
            {status.text}
          </div>
        )}
      </div>

      <form className="card stack" onSubmit={handleSave}>
        <div className="row">
          <h4 style={{ margin: 0 }}>1. Explicit Saved Preferences (User-Controlled)</h4>
          <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={handleClearAll}>
            Clear All Memory
          </button>
        </div>

        <label className="field">
          <span>Favorite cuisines (comma-separated)</span>
          <div className="row">
            <input className="input" value={cuisines} onChange={(e) => setCuisines(e.target.value)} placeholder="e.g. South Indian, Biryani" />
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => handleDeleteField("favorite_cuisines")}>Clear</button>
          </div>
        </label>

        <label className="field">
          <span>Disliked terms to avoid in recommendations (comma-separated — soft preference, not medical allergy rule)</span>
          <div className="row">
            <input className="input" value={disliked} onChange={(e) => setDisliked(e.target.value)} placeholder="e.g. mushroom, bitter gourd" />
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => handleDeleteField("disliked_terms")}>Clear</button>
          </div>
        </label>

        <div className="grid-2">
          <label className="field">
            <span>Preferred spice level (0–5)</span>
            <input className="input" type="number" min={0} max={5} value={spice} onChange={(e) => setSpice(e.target.value)} placeholder="Optional" />
          </label>
          <div className="grid-2">
            <label className="field">
              <span>Min price (₹)</span>
              <input className="input" type="number" min={1} value={minPrice} onChange={(e) => setMinPrice(e.target.value)} placeholder="Optional" />
            </label>
            <label className="field">
              <span>Max price (₹)</span>
              <input className="input" type="number" min={1} value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)} placeholder="Optional" />
            </label>
          </div>
        </div>

        <label className="field">
          <span>Typical notes (max 300 chars — credentials are strictly blocked)</span>
          <textarea className="textarea" rows={2} maxLength={300} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. Prefer quick lunches on weekdays" />
        </label>

        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Saving..." : "Save Preferences"}
          </button>
        </div>
      </form>

      <div className="card stack">
        <h4 style={{ margin: 0 }}>2. Observed Simulated Order History (Read-Only)</h4>
        <div className="muted" style={{ fontSize: "0.82rem" }}>
          Derived strictly from your past simulated orders. Clearing memory above does NOT delete your order history.
        </div>
        {data.observed_order_history.order_count === 0 ? (
          <div className="muted">No simulated orders recorded yet.</div>
        ) : (
          <div className="grid-2">
            <div className="card-flat stack" style={{ gap: 4 }}>
              <strong>Top Cuisines ({data.observed_order_history.order_count} orders)</strong>
              {data.observed_order_history.top_cuisines.map((c) => (
                <div key={c.cuisine} className="row" style={{ fontSize: "0.85rem" }}>
                  <span>{c.cuisine}</span>
                  <span className="badge">{c.orders}</span>
                </div>
              ))}
            </div>
            <div className="card-flat stack" style={{ gap: 4 }}>
              <strong>Recent Dishes</strong>
              {data.observed_order_history.recent_dishes.map((d) => (
                <div key={d.id} className="row" style={{ fontSize: "0.85rem" }}>
                  <span>{d.name}</span>
                  <span className="badge">{d.times_ordered}×</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="card stack">
        <h4 style={{ margin: 0 }}>3. Suggested Preferences (Require Your Approval)</h4>
        <div className="muted" style={{ fontSize: "0.82rem" }}>
          Inferred suggestions are never saved automatically or turned into mandatory dietary rules.
        </div>
        {visibleSuggestions.length === 0 ? (
          <div className="muted">No new suggestions right now.</div>
        ) : (
          visibleSuggestions.map((s) => (
            <div key={`${s.field}:${s.value}`} className="card-flat row wrap">
              <div>
                <strong>{s.value}</strong> <span className="badge">{s.field}</span>
                <div className="muted" style={{ fontSize: "0.8rem" }}>{s.reason}</div>
              </div>
              <div style={{ display: "flex", gap: 6 }}>
                <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => handleApproveSuggestion(s.field, s.value)}>
                  Approve
                </button>
                <button className="btn btn-sm" onClick={() => setDismissed((prev) => [...prev, `${s.field}:${s.value}`])}>
                  Dismiss
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
