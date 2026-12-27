import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import type { BudgetOptimizeResult, OptimizerCombo, Profile } from "../types";
import { WhyRecommended } from "./WhyRecommended";

export function BudgetOptimizerView({
  profile,
  onAddCombo,
}: {
  profile: Profile;
  onAddCombo: (combo: OptimizerCombo) => Promise<void>;
}) {
  const [budget, setBudget] = useState(String(profile.default_budget || 500));
  const [maxItems, setMaxItems] = useState("2");
  const [city, setCity] = useState(profile.city || "");
  const [cuisine, setCuisine] = useState("");
  const [restaurantId, setRestaurantId] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [spice, setSpice] = useState("");

  const [busy, setBusy] = useState(false);
  const [addingKey, setAddingKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<BudgetOptimizeResult | null>(null);

  const handleOptimize = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.optimizeBudget({
        budget_inr: Number(budget),
        max_items: Number(maxItems),
        city: city.trim() || undefined,
        cuisine: cuisine.trim() || undefined,
        restaurant_id: restaurantId.trim() || undefined,
        max_eta_minutes: maxEta ? Number(maxEta) : undefined,
        preferred_spice_level: spice !== "" ? Number(spice) : undefined,
        limit: 5,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Optimization failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleAdd = async (combo: OptimizerCombo, key: string) => {
    setAddingKey(key);
    try {
      await onAddCombo(combo);
    } finally {
      setAddingKey(null);
    }
  };

  return (
    <div className="stack" style={{ maxWidth: 880 }}>
      <form className="card stack" onSubmit={handleOptimize}>
        <div>
          <h3 style={{ margin: 0 }}>AI Budget Optimizer</h3>
          <div className="muted">
            Deterministic bounded meal search over live Supabase catalog prices. Strictly enforces{" "}
            <strong>{profile.diet}</strong> diet
            {profile.allergens.length > 0 ? ` and avoids listed ${profile.allergens.join(", ")}` : ""}.
            Never invents discounts, taxes, delivery fees, or portion sizes.
          </div>
        </div>

        <div className="grid-2">
          <label className="field">
            <span>Target budget (₹)</span>
            <input className="input" type="number" min={1} max={50000} required value={budget} onChange={(e) => setBudget(e.target.value)} />
          </label>
          <label className="field">
            <span>Max items in combination</span>
            <select className="select" value={maxItems} onChange={(e) => setMaxItems(e.target.value)}>
              <option value="1">1 dish (single item)</option>
              <option value="2">Up to 2 dishes</option>
              <option value="3">Up to 3 dishes</option>
            </select>
          </label>
        </div>

        <div className="grid-2">
          <label className="field">
            <span>City</span>
            <input className="input" value={city} onChange={(e) => setCity(e.target.value)} placeholder="e.g. Bengaluru" />
          </label>
          <label className="field">
            <span>Cuisine (optional)</span>
            <input className="input" value={cuisine} onChange={(e) => setCuisine(e.target.value)} placeholder="e.g. South Indian" />
          </label>
        </div>

        <div className="grid-2">
          <label className="field">
            <span>Specific restaurant ID (optional)</span>
            <input className="input" value={restaurantId} onChange={(e) => setRestaurantId(e.target.value)} placeholder="e.g. R001" />
          </label>
          <div className="grid-2">
            <label className="field">
              <span>Max ETA (min)</span>
              <input className="input" type="number" min={1} max={180} value={maxEta} onChange={(e) => setMaxEta(e.target.value)} placeholder="Any" />
            </label>
            <label className="field">
              <span>Spice (0–5)</span>
              <input className="input" type="number" min={0} max={5} value={spice} onChange={(e) => setSpice(e.target.value)} placeholder="Any" />
            </label>
          </div>
        </div>

        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Optimizing..." : "Find Best Combinations"}
          </button>
        </div>
      </form>

      {error && <div className="badge badge-err" style={{ borderRadius: 8, padding: "8px 12px" }}>{error}</div>}

      {result && (
        <div className="stack">
          <div className="card-flat row wrap" style={{ fontSize: "0.84rem" }}>
            <span><strong>{result.message}</strong></span>
            <span className="muted">
              Evaluated {result.combinations_evaluated} combo(s) across {result.restaurants_scanned} restaurant(s) in {result.duration_ms} ms
            </span>
          </div>

          <div className="card-flat" style={{ fontSize: "0.78rem" }}>
            <strong>Scoring weights:</strong>{" "}
            {Object.entries(result.weights).map(([k, v]) => `${k} ${Math.round(v * 100)}%`).join(" · ")}
            {" · "}
            <span className="muted">Personalization: {result.personalization_applied ? "Applied" : "Off"}</span>
          </div>

          {result.results.length === 0 ? (
            <div className="card muted">
              No safe open-restaurant combination fits within ₹{result.budget_inr} with those filters. Try raising the budget or removing optional filters.
            </div>
          ) : (
            result.results.map((combo, idx) => {
              const key = `${combo.restaurant.id}-${idx}`;
              return (
                <div key={key} className="card stack">
                  <div className="row wrap">
                    <div>
                      <strong style={{ fontSize: "1rem" }}>{combo.restaurant.name}</strong>{" "}
                      <span className="badge">{combo.restaurant.id}</span>{" "}
                      <span className="badge">{combo.restaurant.cuisine}</span>
                      <div className="muted" style={{ fontSize: "0.8rem" }}>
                        {combo.explanation_note}
                      </div>
                    </div>
                    <div style={{ textAlign: "right" }}>
                      <strong style={{ fontSize: "1.1rem", color: "var(--accent-strong)" }}>₹{combo.total_inr}</strong>
                      <div className="muted" style={{ fontSize: "0.76rem" }}>₹{combo.remaining_budget_inr} remaining</div>
                    </div>
                  </div>

                  <div className="row wrap" style={{ justifyContent: "flex-start" }}>
                    <span className="badge badge-ok">★ {combo.avg_rating}</span>
                    <span className="badge">~{combo.estimated_eta_minutes} min</span>
                    <span className="badge badge-accent">Score {combo.score}/100</span>
                    <span className="badge badge-ok">Diet OK</span>
                    <span className="badge badge-ok">Tags clear</span>
                    {combo.matched_preferences.map((p) => (
                      <span key={p} className="badge badge-accent">{p}</span>
                    ))}
                  </div>

                  <div className="stack" style={{ gap: 6 }}>
                    {combo.items.map((it) => (
                      <div key={it.dish_id} className="card-flat" style={{ padding: 10 }}>
                        <div className="row">
                          <span><strong>{it.quantity}× {it.dish_name}</strong> <span className="badge">{it.dish_id}</span></span>
                          <strong>₹{it.line_total_inr}</strong>
                        </div>
                        <WhyRecommended explanation={it.explanation} />
                      </div>
                    ))}
                  </div>

                  <div className="row" style={{ justifyContent: "flex-end" }}>
                    <button
                      className="btn btn-sm btn-primary"
                      disabled={addingKey === key}
                      onClick={() => handleAdd(combo, key)}
                    >
                      {addingKey === key ? "Adding..." : "Add Combination to Cart"}
                    </button>
                  </div>
                </div>
              );
            })
          )}

          <div className="muted" style={{ fontSize: "0.76rem" }}>
            {result.missing_information}
          </div>
        </div>
      )}
    </div>
  );
}
