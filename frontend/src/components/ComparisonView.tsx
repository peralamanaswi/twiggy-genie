import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import type { ComparisonResult } from "../types";
import { WhyRecommended } from "./WhyRecommended";

export function ComparisonView({ onAddDish }: { onAddDish: (dishId: string) => Promise<void> }) {
  const [kind, setKind] = useState<"dishes" | "restaurants">("dishes");
  const [idsInput, setIdsInput] = useState("D0001, D0002, D0003");
  const [budget, setBudget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ComparisonResult | null>(null);

  const switchKind = (next: "dishes" | "restaurants") => {
    setKind(next);
    setResult(null);
    setError(null);
    setIdsInput(next === "dishes" ? "D0001, D0002, D0003" : "R001, R002, R013");
  };

  const handleCompare = async (e: FormEvent) => {
    e.preventDefault();
    const ids = idsInput
      .split(",")
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    if (ids.length === 0 || ids.length > 6) {
      setError("Enter between 1 and 6 comma-separated IDs.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res =
        kind === "dishes"
          ? await api.compareDishes(ids, budget ? Number(budget) : undefined)
          : await api.compareRestaurants(ids);
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Comparison failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack" style={{ maxWidth: 920 }}>
      <form className="card stack" onSubmit={handleCompare}>
        <div>
          <h3 style={{ margin: 0 }}>Intelligent Food Comparison</h3>
          <div className="muted">
            Mandatory safety checks run first. Incompatible or closed items are clearly marked and never ranked as valid recommendations.
          </div>
        </div>

        <div className="tabs" style={{ marginBottom: 0 }}>
          <button type="button" className={`tab-btn ${kind === "dishes" ? "active" : ""}`} onClick={() => switchKind("dishes")}>
            Compare Dishes
          </button>
          <button type="button" className={`tab-btn ${kind === "restaurants" ? "active" : ""}`} onClick={() => switchKind("restaurants")}>
            Compare Restaurants
          </button>
        </div>

        <div className="grid-2">
          <label className="field">
            <span>{kind === "dishes" ? "Dish IDs (up to 6)" : "Restaurant IDs (up to 6)"}</span>
            <input
              className="input"
              value={idsInput}
              onChange={(e) => setIdsInput(e.target.value)}
              placeholder={kind === "dishes" ? "D0001, D0002, D0003" : "R001, R002, R013"}
            />
          </label>
          {kind === "dishes" && (
            <label className="field">
              <span>Budget override (₹, optional)</span>
              <input className="input" type="number" min={1} value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="Use profile default" />
            </label>
          )}
        </div>

        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Comparing..." : "Compare Now"}
          </button>
        </div>
      </form>

      {error && <div className="badge badge-err" style={{ borderRadius: 8, padding: "8px 12px" }}>{error}</div>}

      {result && (
        <div className="stack">
          <div className="card-flat" style={{ fontSize: "0.8rem" }}>
            <strong>Documented scoring weights:</strong>{" "}
            {Object.entries(result.weights).map(([k, v]) => `${k} ${Math.round(v * 100)}%`).join(" · ")}
            <div className="muted mt-2">{result.score_disclaimer}</div>
          </div>

          <div className="rec-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))" }}>
            {result.items.map((item) => (
              <div
                key={item.id}
                className="card stack"
                style={{
                  gap: 6,
                  opacity: item.eligible ? 1 : 0.78,
                  borderColor: item.eligible ? "var(--border)" : "var(--err)",
                }}
              >
                <div className="row">
                  <strong>{item.name}</strong>
                  <span className="badge">{item.id}</span>
                </div>

                <div className="row wrap" style={{ justifyContent: "flex-start" }}>
                  {item.eligible ? (
                    <span className="badge badge-ok">Compatible</span>
                  ) : (
                    <span className="badge badge-err">Incompatible</span>
                  )}
                  {item.score !== null && <span className="badge badge-accent">Score {item.score}/100</span>}
                  {item.labels.map((lbl) => (
                    <span key={lbl} className="badge badge-accent">{lbl}</span>
                  ))}
                </div>

                <div className="muted" style={{ fontSize: "0.82rem" }}>
                  {result.kind === "dishes" ? (
                    <>
                      ₹{item.price} · ★ {item.rating} · ~{item.eta_minutes} min · {item.veg_type}
                      {item.jain_friendly ? " (Jain)" : ""} · Spice {item.spice_level}/5
                      <div>{item.restaurant_name} ({item.restaurant_id})</div>
                    </>
                  ) : (
                    <>
                      {item.cuisine} · {item.city} · ★ {item.rating} · ~{item.eta_minutes} min
                      <div>Price band {item.price_band} · From ₹{item.min_dish_price}</div>
                    </>
                  )}
                </div>

                {!item.eligible && item.blockers.length > 0 && (
                  <div className="badge badge-err" style={{ borderRadius: 8, padding: "6px 8px", display: "block" }}>
                    {item.blockers.join(" · ")}
                  </div>
                )}

                {item.explanation && <WhyRecommended explanation={item.explanation} />}

                {result.kind === "dishes" && item.eligible && (
                  <button className="btn btn-sm btn-primary" onClick={() => onAddDish(item.id)}>
                    Add to Cart ({item.id})
                  </button>
                )}
              </div>
            ))}
          </div>

          <div className="muted" style={{ fontSize: "0.76rem" }}>
            {result.missing_information}
          </div>
        </div>
      )}
    </div>
  );
}
