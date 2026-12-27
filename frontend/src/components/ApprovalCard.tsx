import { useState } from "react";
import type { PendingApproval } from "../types";

interface Props {
  approval: PendingApproval;
  onDecide: (approvalId: string, decision: "approve" | "reject", confirmHighValue: boolean) => Promise<void>;
  onEditCart?: () => void;
}

export function ApprovalCard({ approval, onDecide, onEditCart }: Props) {
  const [busy, setBusy] = useState(false);
  const [showHighValueModal, setShowHighValueModal] = useState(false);
  const [hvChecked, setHvChecked] = useState(false);

  const isPlace = approval.action_type === "place_order";
  const summary = approval.summary || {};
  const needsHV = isPlace && approval.requires_high_value_approval;

  const handleApproveClick = async () => {
    if (needsHV) {
      setShowHighValueModal(true);
      return;
    }
    setBusy(true);
    try {
      await onDecide(approval.approval_id, "approve", false);
    } finally {
      setBusy(false);
    }
  };

  const handleHighValueConfirm = async () => {
    if (!hvChecked) return;
    setBusy(true);
    try {
      await onDecide(approval.approval_id, "approve", true);
      setShowHighValueModal(false);
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async () => {
    setBusy(true);
    try {
      await onDecide(approval.approval_id, "reject", false);
    } finally {
      setBusy(false);
    }
  };

  if (approval.status !== "pending") {
    return (
      <div className="card-flat" style={{ width: "100%" }}>
        <div className="row">
          <strong>{isPlace ? "Order Approval" : "Cancellation Approval"}</strong>
          <span className={`badge ${approval.status === "executed" ? "badge-ok" : "badge-warn"}`}>
            {approval.status}
          </span>
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="card" style={{ width: "100%", borderColor: "var(--accent)" }}>
        <div className="row">
          <strong>{isPlace ? "Approve Simulated Order" : "Approve Order Cancellation"}</strong>
          <span className="badge badge-warn">Action required</span>
        </div>

        {isPlace ? (
          <div className="stack mt-2" style={{ gap: 6, fontSize: "0.86rem" }}>
            <div className="row">
              <span className="muted">Restaurant</span>
              <strong>{summary.restaurant_name || summary.restaurant_id}</strong>
            </div>
            {Array.isArray(summary.items) &&
              summary.items.map((it: any) => (
                <div key={it.dish_id} className="row">
                  <span>{it.quantity}× {it.dish_name}</span>
                  <span>₹{it.line_total_inr}</span>
                </div>
              ))}
            <div className="row" style={{ borderTop: "1px solid var(--border)", paddingTop: 6 }}>
              <strong>Total (simulated)</strong>
              <strong>₹{approval.total_inr}</strong>
            </div>
            <div className="row muted">
              <span>ETA: {summary.estimated_eta_minutes} min</span>
              <span>Cart v{approval.cart_version}</span>
            </div>
            {needsHV && (
              <div className="badge badge-warn" style={{ borderRadius: 8, padding: "6px 10px" }}>
                Orders above ₹{approval.high_value_threshold_inr} require a second explicit approval step.
              </div>
            )}
            <div className="muted" style={{ fontSize: "0.75rem" }}>
              Expires at {new Date(approval.expires_at).toLocaleTimeString()} · Simulated competition order (no real charge).
            </div>
          </div>
        ) : (
          <div className="stack mt-2" style={{ gap: 6, fontSize: "0.86rem" }}>
            <div>Cancel order <strong>{approval.target_order_id}</strong>?</div>
            <div className="muted">Reason: {summary.reason || "Cancelled by user"}</div>
            <div className="badge badge-err">CANCELLED is a terminal state and cannot be undone.</div>
          </div>
        )}

        <div className="row wrap mt-3" style={{ justifyContent: "flex-start" }}>
          <button className="btn btn-primary" disabled={busy} onClick={handleApproveClick}>
            {busy ? "Processing..." : isPlace ? (needsHV ? "Review High-Value Approval" : "Confirm Order") : "Confirm Cancel"}
          </button>
          {isPlace && onEditCart && (
            <button className="btn" disabled={busy} onClick={onEditCart}>Edit Cart</button>
          )}
          <button className="btn btn-danger" disabled={busy} onClick={handleReject}>
            Reject
          </button>
        </div>
      </div>

      {showHighValueModal && (
        <div className="modal-backdrop">
          <div className="modal-box">
            <h3 style={{ marginTop: 0 }}>High-Value Order Confirmation</h3>
            <p className="muted">
              This simulated order totals <strong>₹{approval.total_inr}</strong>, which exceeds the
              ₹{approval.high_value_threshold_inr} threshold. Please explicitly confirm before proceeding.
            </p>
            <label style={{ display: "flex", gap: 10, alignItems: "flex-start", margin: "14px 0", fontSize: "0.9rem" }}>
              <input type="checkbox" checked={hvChecked} onChange={(e) => setHvChecked(e.target.checked)} />
              <span>I have reviewed the items and explicitly approve placing this simulated order for ₹{approval.total_inr}.</span>
            </label>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="btn" disabled={busy} onClick={() => setShowHighValueModal(false)}>Back</button>
              <button className="btn btn-primary" disabled={busy || !hvChecked} onClick={handleHighValueConfirm}>
                {busy ? "Placing..." : "Approve & Place Simulated Order"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
