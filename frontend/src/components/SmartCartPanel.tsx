import { useState } from "react";
import type { Cart, PendingApproval, Profile } from "../types";

interface Props {
  cart: Cart | null;
  profile: Profile;
  pendingApproval: PendingApproval | null;
  onUpdateQty: (dishId: string, qty: number) => Promise<void>;
  onRemove: (dishId: string) => Promise<void>;
  onClear: () => Promise<void>;
  onPreviewOrder: () => Promise<void>;
  onOpenActivity: () => void;
  busy?: boolean;
}

export function SmartCartPanel({
  cart,
  profile,
  pendingApproval,
  onUpdateQty,
  onRemove,
  onClear,
  onPreviewOrder,
  onOpenActivity,
  busy = false,
}: Props) {
  const [confirmClear, setConfirmClear] = useState(false);

  const items = cart?.items ?? [];
  const total = cart?.total_inr ?? 0;
  const budget = profile.default_budget;
  const remaining = budget !== null ? budget - total : null;
  const pct = budget ? Math.min(100, Math.round((total / budget) * 100)) : 0;
  const overBudget = budget !== null && total > budget;

  return (
    <div className="stack">
      {/* Smart Cart */}
      <section className="card-flat">
        <div className="row">
          <strong style={{ fontSize: "0.95rem" }}>Smart Cart</strong>
          {items.length > 0 && <span className="badge badge-accent">v{cart?.version}</span>}
        </div>
        {cart?.restaurant_name && (
          <div className="muted mt-2">
            From <strong>{cart.restaurant_name}</strong> ({cart.restaurant_id})
          </div>
        )}

        {items.length === 0 ? (
          <p className="muted mt-2" style={{ marginBottom: 0 }}>
            Your cart is empty. Ask Genie or browse Explore Food to add dishes.
          </p>
        ) : (
          <div className="stack mt-2">
            {items.map((item) => (
              <div key={item.dish_id} style={{ borderBottom: "1px solid var(--border)", paddingBottom: 8 }}>
                <div className="row">
                  <span style={{ fontWeight: 600, fontSize: "0.86rem" }}>{item.dish_name}</span>
                  <span style={{ fontWeight: 700, fontSize: "0.86rem" }}>₹{item.line_total_inr}</span>
                </div>
                <div className="row mt-2">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <button
                      className="btn btn-sm"
                      disabled={busy}
                      onClick={() => (item.quantity > 1 ? onUpdateQty(item.dish_id, item.quantity - 1) : onRemove(item.dish_id))}
                    >
                      −
                    </button>
                    <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>{item.quantity}</span>
                    <button
                      className="btn btn-sm"
                      disabled={busy}
                      onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                    >
                      +
                    </button>
                  </div>
                  <button className="btn btn-sm btn-ghost" disabled={busy} onClick={() => onRemove(item.dish_id)}>
                    Remove
                  </button>
                </div>
              </div>
            ))}

            <div className="row">
              <span className="muted">Simulated total</span>
              <strong style={{ fontSize: "1.05rem" }}>₹{total}</strong>
            </div>
            {cart?.estimated_eta_minutes !== null && cart?.estimated_eta_minutes !== undefined && (
              <div className="row">
                <span className="muted">Estimated ETA</span>
                <span className="badge">{cart.estimated_eta_minutes} min</span>
              </div>
            )}
            <div className="muted" style={{ fontSize: "0.72rem" }}>
              Catalog dish prices only — no unverified taxes, fees, or discounts added.
            </div>

            <button className="btn btn-primary btn-full" disabled={busy || overBudget} onClick={onPreviewOrder}>
              Preview Order
            </button>
            {!confirmClear ? (
              <button className="btn btn-sm btn-ghost btn-full" disabled={busy} onClick={() => setConfirmClear(true)}>
                Clear cart
              </button>
            ) : (
              <div className="row">
                <button className="btn btn-sm btn-danger" onClick={() => { setConfirmClear(false); onClear(); }}>
                  Confirm clear
                </button>
                <button className="btn btn-sm" onClick={() => setConfirmClear(false)}>Keep</button>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Budget Indicator */}
      <section className="card-flat">
        <div className="row">
          <strong style={{ fontSize: "0.9rem" }}>Budget Monitor</strong>
          <span className={`badge ${overBudget ? "badge-err" : "badge-ok"}`}>
            {budget === null ? "No limit" : overBudget ? "Exceeded" : `${pct}% used`}
          </span>
        </div>
        {budget !== null ? (
          <>
            <div className="progress-track">
              <div className={`progress-fill ${overBudget ? "over" : ""}`} style={{ width: `${pct}%` }} />
            </div>
            <div className="row muted" style={{ fontSize: "0.8rem" }}>
              <span>₹{total} / ₹{budget}</span>
              <span>{overBudget ? `Over by ₹${Math.abs(remaining ?? 0)}` : `₹${remaining} left`}</span>
            </div>
          </>
        ) : (
          <p className="muted mt-2" style={{ marginBottom: 0 }}>Set a default budget in Profile to enforce limits automatically.</p>
        )}
      </section>

      {/* Genie Shield */}
      <section className="card-flat">
        <div className="row">
          <strong style={{ fontSize: "0.9rem" }}>🛡️ Genie Shield</strong>
          <span className="badge badge-ok">Enforced</span>
        </div>
        <div className="stack mt-2" style={{ gap: 6, fontSize: "0.82rem" }}>
          <div className="row"><span>Diet rule</span><span className="badge badge-accent">{profile.diet}</span></div>
          <div className="row">
            <span>Blocked allergens</span>
            <span className="badge">{profile.allergens.length ? profile.allergens.join(", ") : "none"}</span>
          </div>
          <div className="row">
            <span>Approval status</span>
            <span className={`badge ${pendingApproval ? "badge-warn" : "badge-ok"}`}>
              {pendingApproval ? "Awaiting approval" : "Protected"}
            </span>
          </div>
          <div className="muted" style={{ fontSize: "0.73rem", borderTop: "1px solid var(--border)", paddingTop: 6 }}>
            Safety note: Allergen checks use dataset tags only. Full ingredient lists and kitchen cross-contact information are unavailable.
          </div>
        </div>
      </section>

      <button className="btn btn-sm btn-full" onClick={onOpenActivity}>
        View Agent Activity
      </button>
    </div>
  );
}
