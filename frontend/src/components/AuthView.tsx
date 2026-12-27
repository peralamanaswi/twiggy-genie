import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { AuthResponse, DietType } from "../types";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"];

export function AuthView({
  onAuth,
  initialMode = "login",
  onBackHome,
  onModeChange,
}: {
  onAuth: (res: AuthResponse) => void;
  initialMode?: "login" | "signup";
  onBackHome?: () => void;
  onModeChange?: (mode: "login" | "signup") => void;
}) {
  const [mode, setMode] = useState<"login" | "signup">(initialMode);

  useEffect(() => {
    setMode(initialMode);
  }, [initialMode]);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState("500");
  const [address, setAddress] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res =
        mode === "login"
          ? await api.login(email, password)
          : await api.signup({
              name: name || null,
              email,
              password,
              city,
              diet,
              allergens,
              delivery_address: address || null,
              default_budget: budget ? Number(budget) : null,
            });
      onAuth(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to authenticate right now.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-shell">
      <section className="auth-hero">
        <div>
          <div className="auth-brand">Twiggy Genie</div>
          <h1>Your cravings. Your rules. Genie&apos;s intelligence.</h1>
          <p>
            An AI-powered food commerce assistant built on authenticated MCP tools,
            deterministic safety guardrails, and human-in-the-loop order approval.
          </p>
          <div className="auth-pillars">
            <div className="auth-pillar">🛡️ <strong>Genie Shield:</strong> Server-enforced diet, allergen &amp; budget checks.</div>
            <div className="auth-pillar">⚡ <strong>Genie Autopilot:</strong> Real MCP tool execution with multi-LLM fallback.</div>
            <div className="auth-pillar">✅ <strong>Human Approval:</strong> Zero orders placed without explicit confirmation.</div>
          </div>
        </div>
        <div className="muted" style={{ color: "rgba(255,255,255,0.8)" }}>
          India AI Open Round 2 · Simulated food-ordering demo (no real payments)
        </div>
      </section>

      <section className="auth-form-pane">
        <div className="card auth-card">
          {onBackHome && (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              style={{ marginBottom: 10, paddingLeft: 0 }}
              onClick={onBackHome}
            >
              ← Back to homepage
            </button>
          )}
          <div className="tabs">
            <button
              type="button"
              className={`tab-btn ${mode === "login" ? "active" : ""}`}
              onClick={() => { setMode("login"); setError(null); onModeChange?.("login"); }}
            >
              Sign in
            </button>
            <button
              type="button"
              className={`tab-btn ${mode === "signup" ? "active" : ""}`}
              onClick={() => { setMode("signup"); setError(null); onModeChange?.("signup"); }}
            >
              Create account
            </button>
          </div>

          <form onSubmit={handleSubmit} className="stack">
            {mode === "signup" && (
              <label className="field">
                Name
                <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Asha Rao" />
              </label>
            )}

            <label className="field">
              Email
              <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
            </label>

            <label className="field">
              Password
              <input className="input" type="password" required minLength={mode === "signup" ? 8 : 1} value={password} onChange={(e) => setPassword(e.target.value)} placeholder={mode === "signup" ? "At least 8 characters" : "Your password"} />
            </label>

            {mode === "signup" && (
              <>
                <div className="grid-2">
                  <label className="field">
                    City
                    <select className="select" value={city} onChange={(e) => setCity(e.target.value)}>
                      {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </label>
                  <label className="field">
                    Diet
                    <select className="select" value={diet} onChange={(e) => setDiet(e.target.value as DietType)}>
                      <option value="veg">Vegetarian</option>
                      <option value="jain">Jain</option>
                      <option value="eggetarian">Eggetarian</option>
                      <option value="nonveg">Non-Vegetarian</option>
                    </select>
                  </label>
                </div>

                <label className="field">
                  Default budget (₹)
                  <input className="input" type="number" min={50} value={budget} onChange={(e) => setBudget(e.target.value)} />
                </label>

                <label className="field">
                  Delivery address (optional)
                  <input className="input" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Street, area, landmark" />
                </label>

                <div className="field">
                  <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>Allergens to avoid</span>
                  <div className="row wrap" style={{ justifyContent: "flex-start" }}>
                    {ALLERGENS.map((a) => (
                      <button
                        type="button"
                        key={a}
                        className={`chip ${allergens.includes(a) ? "badge-err" : ""}`}
                        onClick={() => toggleAllergen(a)}
                      >
                        {a.replace("_", " ")}
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}

            {error && <div className="badge badge-err" style={{ padding: "8px 12px", borderRadius: 10 }}>{error}</div>}

            <button type="submit" className="btn btn-primary btn-full" disabled={busy}>
              {busy ? "Please wait..." : mode === "login" ? "Sign in to Twiggy Genie" : "Create account"}
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}
