import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { Order, OrderTracking, PendingApproval } from "../types";
import { ApprovalCard } from "./ApprovalCard";

export function OrdersView({
  onApprovalDecided,
}: {
  onApprovalDecided: () => void;
}) {
  const [orders, setOrders] = useState<Order[]>([]);
  const [tracking, setTracking] = useState<Record<string, OrderTracking>>({});
  const [cancelApproval, setCancelApproval] = useState<PendingApproval | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listOrders();
      setOrders(list);
      const tracks: Record<string, OrderTracking> = {};
      for (const o of list.slice(0, 10)) {
        tracks[o.order_id] = await api.trackOrder(o.order_id);
      }
      setTracking(tracks);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load orders.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const requestCancel = async (orderId: string) => {
    setError(null);
    try {
      const res = await api.createCancelApproval(orderId, "Cancelled from My Orders");
      setCancelApproval(res.approval);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to request cancellation.");
    }
  };

  const handleDecide = async (approvalId: string, decision: "approve" | "reject", confirmHV: boolean) => {
    setError(null);
    try {
      await api.decideApproval(approvalId, decision, confirmHV);
      setCancelApproval(null);
      await load();
      onApprovalDecided();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Cancellation failed.");
    }
  };

  if (loading) return <p className="muted">Loading your orders...</p>;

  return (
    <div className="stack">
      <div className="row">
        <span className="muted">All orders are simulated competition records (no real courier or payment).</span>
        <button className="btn btn-sm" onClick={load}>Refresh</button>
      </div>
      {error && <div className="badge badge-err" style={{ padding: 10, borderRadius: 10 }}>{error}</div>}
      {cancelApproval && (
        <ApprovalCard approval={cancelApproval} onDecide={handleDecide} />
      )}
      {orders.length === 0 ? (
        <div className="card-flat muted">No simulated orders placed yet.</div>
      ) : (
        orders.map((o) => {
          const tr = tracking[o.order_id];
          return (
            <div key={o.order_id} className="card-flat stack">
              <div className="row wrap">
                <div>
                  <strong>Order {o.order_id.slice(0, 8)}</strong>{" "}
                  <span className="badge">{o.restaurant_id}</span>{" "}
                  <span className="badge">Simulated</span>
                </div>
                <span className={`badge ${o.status === "CANCELLED" ? "badge-err" : o.status === "DELIVERED" ? "badge-ok" : "badge-accent"}`}>
                  {o.status}
                </span>
              </div>
              <div className="muted" style={{ fontSize: "0.84rem" }}>
                {o.items.map((it) => `${it.quantity}× ${it.dish_name}`).join(", ")} · <strong>₹{o.total_inr}</strong> · ETA {o.eta_minutes} min
              </div>
              {tr && (
                <div className="timeline">
                  {tr.timeline.map((step) => (
                    <div key={step.status} className="tl-step">
                      <span className={`tl-dot ${step.status === "CANCELLED" ? "cancel" : step.reached ? "done" : ""}`} />
                      <span style={{ fontWeight: step.reached ? 600 : 400 }}>{step.status}</span>
                      <span className="muted" style={{ fontSize: "0.75rem" }}>
                        {new Date(step.at).toLocaleTimeString()}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              {tr?.can_cancel && (
                <div>
                  <button className="btn btn-sm btn-danger" onClick={() => requestCancel(o.order_id)}>
                    Request Cancellation
                  </button>
                </div>
              )}
            </div>
          );
        })
      )}
    </div>
  );
}
