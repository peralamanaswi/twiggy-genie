import { FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, getStoredToken, setStoredToken, streamChat } from "./api";
import { ActivityPanel } from "./components/ActivityPanel";
import { ApprovalCard } from "./components/ApprovalCard";
import { AuthView } from "./components/AuthView";
import { BudgetOptimizerView } from "./components/BudgetOptimizerView";
import { ComparisonView } from "./components/ComparisonView";
import { ExploreView } from "./components/ExploreView";
import { GenieAIConnectSidebar } from "./components/GenieAIConnectSidebar";
import { LandingPage } from "./components/landing/LandingPage";
import { MemoryView } from "./components/MemoryView";
import { OrdersView } from "./components/OrdersView";
import { PoweredBySection } from "./components/PoweredBySection";
import { ProfileView } from "./components/ProfileView";
import { SmartCartPanel } from "./components/SmartCartPanel";
import { WhyRecommended } from "./components/WhyRecommended";
import { useAppRoute } from "./router";
import type {
  ActivityEvent,
  ActivityMetrics,
  AIConnectState,
  AuthResponse,
  Cart,
  ChatCard,
  ChatMessage,
  ConversationSummary,
  OptimizerCombo,
  PendingApproval,
  Profile,
  ProviderInfo,
} from "./types";

type NavKey = "chat" | "explore" | "memory" | "optimizer" | "compare" | "orders" | "profile" | "activity" | "settings";

const STARTER_PROMPTS = [
  "Find a vegetarian meal under ₹300",
  "Show me highly rated restaurants",
  "Find spicy food without peanuts",
  "Recommend a quick dinner",
  "Show my current cart",
];

function renderCards(
  cards: ChatCard[] | undefined,
  profile: Profile,
  onAddDish: (dishId: string) => Promise<void>,
  onDecideApproval: (id: string, d: "approve" | "reject", hv: boolean) => Promise<void>
) {
  if (!cards || cards.length === 0) return null;
  return (
    <div className="stack" style={{ width: "100%" }}>
      {cards.map((card, idx) => {
        if (card.type === "restaurants" && Array.isArray(card.items)) {
          return (
            <div key={idx} className="rec-grid">
              {card.items.map((r: any) => (
                <div key={r.id} className="card-flat stack" style={{ gap: 4 }}>
                  <div className="row">
                    <strong>{r.name}</strong>
                    <span className="badge badge-ok">★ {r.rating}</span>
                  </div>
                  <div className="muted" style={{ fontSize: "0.8rem" }}>
                    {r.cuisine} · {r.city} · {r.estimated_eta_minutes ?? "—"} min
                  </div>
                  <div className="row wrap" style={{ justifyContent: "flex-start" }}>
                    <span className="badge">{r.id}</span>
                    <span className="badge badge-ok">Open</span>
                  </div>
                </div>
              ))}
            </div>
          );
        }
        if (card.type === "menu" && Array.isArray(card.dishes)) {
          return (
            <div key={idx} className="stack" style={{ gap: 8 }}>
              <div className="rec-grid">
                {card.dishes.map((d: any) => {
                  const withinBudget = !profile.default_budget || d.price <= profile.default_budget;
                  return (
                    <div key={d.id} className="card-flat stack" style={{ gap: 6 }}>
                      <div className="dish-art" style={{ height: 48, fontSize: "1.2rem" }}>
                        <span>{d.veg_type === "veg" ? "🥗" : d.veg_type === "egg" ? "🥚" : "🍛"}</span>
                        <span className="badge badge-ok">★ {d.rating}</span>
                      </div>
                      <div className="row">
                        <strong style={{ fontSize: "0.88rem" }}>{d.name}</strong>
                        <strong>₹{d.price}</strong>
                      </div>
                      <div className="row wrap" style={{ justifyContent: "flex-start" }}>
                        <span className={`badge ${d.veg_type === "veg" ? "badge-ok" : d.veg_type === "egg" ? "badge-warn" : "badge-err"}`}>
                          {d.veg_type}
                        </span>
                        {d.jain_friendly && <span className="badge badge-ok">Jain</span>}
                        <span className="badge">~{d.eta_minutes ?? d.prep_minutes}m</span>
                        {withinBudget && profile.default_budget && <span className="badge badge-accent">Within budget</span>}
                      </div>
                      <button className="btn btn-sm btn-primary" onClick={() => onAddDish(d.id)}>
                        Add ({d.id})
                      </button>
                    </div>
                  );
                })}
              </div>
              <div className="muted" style={{ fontSize: "0.74rem" }}>
                Allergen tags reflect catalog data only; full ingredient and cross-contact details are unavailable.
              </div>
            </div>
          );
        }
        if (card.type === "approval" && card.approval) {
          return (
            <ApprovalCard
              key={card.approval.approval_id || idx}
              approval={card.approval as PendingApproval}
              onDecide={onDecideApproval}
            />
          );
        }
        if (card.type === "order_status" && card.tracking) {
          const tr = card.tracking;
          return (
            <div key={idx} className="card-flat" style={{ width: "100%" }}>
              <div className="row">
                <strong>Order {String(tr.order_id).slice(0, 8)}</strong>
                <span className="badge badge-accent">{tr.status}</span>
              </div>
              <div className="muted mt-2" style={{ fontSize: "0.8rem" }}>
                Simulated ETA: {tr.eta_minutes} min
              </div>
            </div>
          );
        }
        if (card.type === "recovery" && card.recovery) {
          const rec = card.recovery;
          return (
            <div key={idx} className="card-flat stack" style={{ width: "100%", borderColor: "var(--warn)" }}>
              <div className="row wrap">
                <strong>Genie Recovery — Safe Alternatives</strong>
                <span className="badge badge-warn">{rec.category}</span>
              </div>
              <div className="muted" style={{ fontSize: "0.82rem" }}>{rec.message}</div>
              {Array.isArray(rec.alternatives) && rec.alternatives.length > 0 && (
                <div className="rec-grid">
                  {rec.alternatives.slice(0, 4).map((alt: any, ai: number) => (
                    <div key={alt.id || alt.restaurant?.id || ai} className="card-flat stack" style={{ gap: 4, padding: 10 }}>
                      <strong>{alt.name || alt.restaurant?.name}</strong>
                      <div className="muted" style={{ fontSize: "0.78rem" }}>
                        {alt.cuisine || alt.restaurant?.cuisine}
                        {alt.rating ? ` · ★ ${alt.rating}` : ""}
                        {alt.total_inr ? ` · ₹${alt.total_inr}` : ""}
                        {alt.estimated_eta_minutes ? ` · ~${alt.estimated_eta_minutes}m` : ""}
                      </div>
                      {Array.isArray(alt.items) && alt.items[0] && (
                        <button className="btn btn-sm btn-primary" onClick={() => onAddDish(alt.items[0].dish_id)}>
                          Add {alt.items[0].dish_name}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        }
        if (card.type === "optimizer" && card.result) {
          const opt = card.result;
          return (
            <div key={idx} className="stack" style={{ width: "100%", gap: 8 }}>
              <div className="badge badge-accent" style={{ alignSelf: "flex-start" }}>
                Budget Optimizer · {opt.combinations_evaluated} evaluated · {opt.duration_ms} ms
              </div>
              {(opt.results || []).slice(0, 3).map((combo: OptimizerCombo, ci: number) => (
                <div key={ci} className="card-flat stack" style={{ gap: 6 }}>
                  <div className="row wrap">
                    <strong>{combo.restaurant.name} ({combo.restaurant.id})</strong>
                    <strong>₹{combo.total_inr} <span className="muted" style={{ fontSize: "0.76rem" }}>(₹{combo.remaining_budget_inr} left)</span></strong>
                  </div>
                  <div className="muted" style={{ fontSize: "0.78rem" }}>{combo.explanation_note}</div>
                  {combo.items.map((it) => (
                    <div key={it.dish_id} className="row wrap" style={{ fontSize: "0.82rem" }}>
                      <span>{it.quantity}× {it.dish_name} (₹{it.line_total_inr})</span>
                      <button className="btn btn-sm btn-primary" onClick={() => onAddDish(it.dish_id)}>Add</button>
                    </div>
                  ))}
                  {combo.items[0]?.explanation && <WhyRecommended explanation={combo.items[0].explanation} />}
                </div>
              ))}
            </div>
          );
        }
        if (card.type === "comparison" && card.result) {
          const comp = card.result;
          return (
            <div key={idx} className="stack" style={{ width: "100%", gap: 8 }}>
              <div className="rec-grid">
                {(comp.items || []).map((item: any) => (
                  <div key={item.id} className="card-flat stack" style={{ gap: 4, borderColor: item.eligible ? "var(--border)" : "var(--err)" }}>
                    <div className="row">
                      <strong>{item.name}</strong>
                      <span className="badge">{item.id}</span>
                    </div>
                    <div className="row wrap" style={{ justifyContent: "flex-start" }}>
                      <span className={`badge ${item.eligible ? "badge-ok" : "badge-err"}`}>
                        {item.eligible ? "Compatible" : "Incompatible"}
                      </span>
                      {item.score !== null && <span className="badge badge-accent">{item.score}/100</span>}
                      {(item.labels || []).map((l: string) => <span key={l} className="badge badge-accent">{l}</span>)}
                    </div>
                    <div className="muted" style={{ fontSize: "0.78rem" }}>
                      {comp.kind === "dishes" ? `₹${item.price} · ★ ${item.rating} · ~${item.eta_minutes}m` : `${item.cuisine} · ★ ${item.rating} · ~${item.eta_minutes}m`}
                    </div>
                    {!item.eligible && item.blockers?.length > 0 && (
                      <div className="muted" style={{ fontSize: "0.74rem", color: "var(--err)" }}>{item.blockers.join(" · ")}</div>
                    )}
                    {item.explanation && <WhyRecommended explanation={item.explanation} />}
                  </div>
                ))}
              </div>
              <div className="muted" style={{ fontSize: "0.72rem" }}>{comp.score_disclaimer}</div>
            </div>
          );
        }
        return null;
      })}
    </div>
  );
}

export default function App() {
  const [route, go] = useAppRoute();
  const [theme, setTheme] = useState<"light" | "dark">(() =>
    (localStorage.getItem("twiggy_theme") as "light" | "dark") || "light"
  );
  const [profile, setProfile] = useState<Profile | null>(null);
  const [booting, setBooting] = useState(true);
  const [nav, setNav] = useState<NavKey>("chat");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [mobileCartOpen, setMobileCartOpen] = useState(false);

  const [cart, setCart] = useState<Cart | null>(null);
  const [cartBusy, setCartBusy] = useState(false);
  const [toast, setToast] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [liveStage, setLiveStage] = useState<string | null>(null);
  const [lastUserMsg, setLastUserMsg] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const [pendingApprovals, setPendingApprovals] = useState<PendingApproval[]>([]);
  const [directPreview, setDirectPreview] = useState<any | null>(null);
  const [directHVChecked, setDirectHVChecked] = useState(false);
  const [directBusy, setDirectBusy] = useState(false);

  const [activity, setActivity] = useState<ActivityEvent[]>([]);
  const [activityMetrics, setActivityMetrics] = useState<ActivityMetrics | null>(null);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [aiState, setAiState] = useState<AIConnectState | null>(null);
  const [offerDemoSwitch, setOfferDemoSwitch] = useState(false);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("twiggy_theme", theme);
  }, [theme]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);

  const showToast = (kind: "ok" | "err", text: string) => {
    setToast({ kind, text });
    window.setTimeout(() => setToast(null), 4000);
  };

  const logout = (redirectHome = true) => {
    api.logout().catch(() => {});
    setStoredToken(null);
    setProfile(null);
    setCart(null);
    setMessages([]);
    setConversations([]);
    setPendingApprovals([]);
    setActivity([]);
    setActivityMetrics(null);
    setAiState(null);
    setOfferDemoSwitch(false);
    if (redirectHome) go("/", { replace: true });
  };

  const refreshWorkspace = async () => {
    try {
      const [c, a, convs, acts, metrics, prov, ai] = await Promise.all([
        api.getCart(),
        api.listPendingApprovals(),
        api.listConversations(),
        api.listActivity(),
        api.getActivityMetrics(),
        api.listProviders(),
        api.getAIStatus(),
      ]);
      setCart(c);
      setPendingApprovals(a.approvals);
      setConversations(convs.conversations);
      setActivity(acts.events);
      setActivityMetrics(metrics);
      setProviders(prov.providers);
      setAiState(ai);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        logout();
      }
    }
  };

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setBooting(false);
      return;
    }
    api
      .getProfile()
      .then(async (p) => {
        setProfile(p);
        await refreshWorkspace();
      })
      .catch(() => logout(false))
      .finally(() => setBooting(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleAuth = async (res: AuthResponse) => {
    setStoredToken(res.access_token);
    setProfile(res.profile);
    go("/app", { replace: true });
    await refreshWorkspace();
  };

  const handleAddDish = async (dishId: string) => {
    setCartBusy(true);
    try {
      const updated = await api.addToCart(dishId, 1);
      setCart(updated);
      const pending = await api.listPendingApprovals();
      setPendingApprovals(pending.approvals);
      showToast("ok", `Added ${dishId} to cart.`);
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Could not add dish.");
    } finally {
      setCartBusy(false);
    }
  };

  const handleAddCombo = async (combo: OptimizerCombo) => {
    setCartBusy(true);
    try {
      let updated: Cart | null = null;
      for (const it of combo.items) {
        updated = await api.addToCart(it.dish_id, it.quantity);
      }
      if (updated) setCart(updated);
      setPendingApprovals((await api.listPendingApprovals()).approvals);
      showToast("ok", `Added ${combo.items.length} dish(es) from ${combo.restaurant.name} to cart.`);
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Could not add combination to cart.");
    } finally {
      setCartBusy(false);
    }
  };

  const handleUpdateQty = async (dishId: string, qty: number) => {
    setCartBusy(true);
    try {
      const updated = await api.updateCartItem(dishId, qty);
      setCart(updated);
      setPendingApprovals((await api.listPendingApprovals()).approvals);
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Could not update quantity.");
    } finally {
      setCartBusy(false);
    }
  };

  const handleRemove = async (dishId: string) => {
    setCartBusy(true);
    try {
      const updated = await api.removeCartItem(dishId);
      setCart(updated);
      setPendingApprovals((await api.listPendingApprovals()).approvals);
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Could not remove dish.");
    } finally {
      setCartBusy(false);
    }
  };

  const handleClear = async () => {
    setCartBusy(true);
    try {
      const updated = await api.clearCart();
      setCart(updated);
      setPendingApprovals([]);
      showToast("ok", "Cart cleared.");
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Could not clear cart.");
    } finally {
      setCartBusy(false);
    }
  };

  const handlePreviewOrder = async () => {
    setCartBusy(true);
    try {
      const prev = await api.previewOrder();
      setDirectPreview(prev);
      setDirectHVChecked(false);
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Could not preview order.");
    } finally {
      setCartBusy(false);
    }
  };

  const handleConfirmDirectPreview = async () => {
    if (!directPreview) return;
    if (directPreview.requires_high_value_confirmation && !directHVChecked) return;
    setDirectBusy(true);
    try {
      const ord = await api.placeOrderDirect(
        directPreview.confirmation_id,
        directPreview.requires_high_value_confirmation ? directHVChecked : false,
        `ui-order-${directPreview.cart_version}-${Date.now()}`
      );
      setDirectPreview(null);
      await refreshWorkspace();
      setNav("orders");
      showToast("ok", `Simulated order ${ord.order_id.slice(0, 8)} placed!`);
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Order placement failed.");
    } finally {
      setDirectBusy(false);
    }
  };

  const handleDecideApproval = async (approvalId: string, decision: "approve" | "reject", confirmHV: boolean) => {
    try {
      const res = await api.decideApproval(approvalId, decision, confirmHV);
      await refreshWorkspace();
      if (decision === "approve" && res.order) {
        showToast("ok", `Approved! Order ${res.order.order_id.slice(0, 8)} (${res.order.status}).`);
      } else {
        showToast("ok", "Approval rejected. No order placed.");
      }
      // Update inline card status
      setMessages((prev) =>
        prev.map((m) => ({
          ...m,
          cards: m.cards?.map((c) =>
            c.type === "approval" && c.approval?.approval_id === approvalId
              ? { ...c, approval: res.approval }
              : c
          ),
        }))
      );
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Approval failed.");
    }
  };

  const sendMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;
    setInput("");
    setLastUserMsg(trimmed);
    setStreaming(true);
    setLiveStage("Understanding request");

    const userMsg: ChatMessage = { id: `u-${Date.now()}`, role: "user", content: trimmed };
    const assistantId = `a-${Date.now()}`;
    setMessages((prev) => [...prev, userMsg, { id: assistantId, role: "assistant", content: "", cards: [] }]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamChat(
        trimmed,
        activeConvId,
        (eventType, data) => {
          if (eventType === "message_start" && data.conversation_id) {
            setActiveConvId(data.conversation_id);
          } else if (eventType === "tool_start") {
            setLiveStage(data.stage || `Running ${data.tool_name}`);
          } else if (eventType === "provider_fallback") {
            setLiveStage(`Switching provider (${data.reason})`);
          } else if (eventType === "message_delta") {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + (data.text || "") } : m))
            );
          } else if (eventType === "cart_updated") {
            setCart(data as Cart);
          } else if (eventType === "approval_required") {
            setPendingApprovals((prev) => [data as PendingApproval, ...prev]);
          } else if (eventType === "error") {
            setLiveStage(null);
            if (data.offer_demo_switch) setOfferDemoSwitch(true);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId && !m.content ? { ...m, content: data.message || "Error occurred." } : m
              )
            );
          } else if (eventType === "message_end") {
            setLiveStage(null);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      provider: data.provider,
                      model: data.model,
                      cards: data.cards || [],
                    }
                  : m
              )
            );
          }
        },
        controller.signal
      );
      await refreshWorkspace();
    } catch (err: any) {
      if (err?.name !== "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, content: err instanceof ApiError ? err.message : "Unable to reach Genie right now." }
              : m
          )
        );
      }
    } finally {
      setStreaming(false);
      setLiveStage(null);
      abortRef.current = null;
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    sendMessage(input);
  };

  const openConversation = async (id: string) => {
    try {
      const conv = await api.getConversation(id);
      setActiveConvId(conv.id);
      setMessages(conv.messages);
      setNav("chat");
      setMobileNavOpen(false);
    } catch (err) {
      showToast("err", err instanceof ApiError ? err.message : "Could not load conversation.");
    }
  };

  const startNewChat = () => {
    setActiveConvId(null);
    setMessages([]);
    setNav("chat");
    setMobileNavOpen(false);
  };

  useEffect(() => {
    if (profile && (route === "/login" || route === "/signup")) {
      go("/app", { replace: true });
    } else if (!booting && !profile && route === "/app") {
      go("/login", { replace: true });
    }
  }, [booting, profile, route, go]);

  // Public homepage always renders immediately at `/` without waiting for auth boot.
  if (route === "/") {
    return (
      <LandingPage
        isAuthenticated={Boolean(profile)}
        onSignIn={() => go("/login")}
        onGetStarted={() => go("/signup")}
        onOpenApp={() => go("/app")}
      />
    );
  }

  if (booting) {
    return (
      <div style={{ display: "grid", placeItems: "center", height: "100vh", background: "#0C0C0E", color: "#FFF4E6" }}>
        <p style={{ color: "#B6AAA0" }}>Loading Twiggy Genie...</p>
      </div>
    );
  }

  if (!profile) {
    return (
      <AuthView
        initialMode={route === "/signup" ? "signup" : "login"}
        onAuth={handleAuth}
        onBackHome={() => go("/")}
        onModeChange={(m) => go(m === "signup" ? "/signup" : "/login", { replace: true })}
      />
    );
  }

  const showRightPanel = nav === "chat" || nav === "explore" || nav === "optimizer" || nav === "compare";

  return (
    <div className={`shell ${showRightPanel ? "" : "no-right"}`}>
      {/* Left Sidebar */}
      <aside className={`sidebar ${mobileNavOpen ? "mobile-open" : ""}`}>
        <div className="brand-box">
          <div className="row">
            <span className="brand-title">Twiggy Genie</span>
            <button className="btn btn-sm mobile-only" onClick={() => setMobileNavOpen(false)}>✕</button>
          </div>
          <div className="brand-sub">Your cravings. Your rules. Genie&apos;s intelligence.</div>
        </div>

        {(
          [
            ["chat", "✨ Genie Autopilot"],
            ["explore", "🍽️ Explore Food"],
            ["optimizer", "💡 Budget Optimizer"],
            ["compare", "⚖️ Food Comparison"],
            ["memory", "🧠 Genie Memory"],
            ["orders", "📦 My Orders"],
            ["profile", "🛡️ Profile & Rules"],
            ["activity", "📊 Agent Activity"],
            ["settings", "⚙️ Settings"],
          ] as [NavKey, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            className={`nav-item ${nav === key ? "active" : ""}`}
            onClick={() => { setNav(key); setMobileNavOpen(false); }}
          >
            {label}
          </button>
        ))}

        {nav === "chat" && conversations.length > 0 && (
          <div style={{ marginTop: 10 }}>
            <div className="row" style={{ padding: "0 6px" }}>
              <span className="muted" style={{ fontSize: "0.74rem", fontWeight: 700 }}>HISTORY</span>
              <button className="btn btn-sm btn-ghost" onClick={startNewChat}>+ New</button>
            </div>
            <div className="stack" style={{ gap: 2, marginTop: 4 }}>
              {conversations.slice(0, 8).map((c) => (
                <button
                  key={c.id}
                  className={`nav-item ${activeConvId === c.id ? "active" : ""}`}
                  style={{ fontSize: "0.8rem", padding: "6px 10px", fontWeight: 500 }}
                  onClick={() => openConversation(c.id)}
                >
                  <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {c.title}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}

        <GenieAIConnectSidebar
          state={aiState}
          onStateChange={(next) => { setAiState(next); setOfferDemoSwitch(false); }}
          onActivityRefresh={refreshWorkspace}
        />

        <div className="sidebar-footer">
          <div className="muted" style={{ fontSize: "0.76rem", padding: "0 6px" }}>
            {profile.name || profile.email} · {profile.city}
          </div>
          <button className="btn btn-sm" onClick={() => go("/")}>🏠 Homepage</button>
          <button className="btn btn-sm" onClick={() => setTheme(theme === "light" ? "dark" : "light")}>
            {theme === "light" ? "🌙 Dark mode" : "☀️ Light mode"}
          </button>
          <button className="btn btn-sm btn-ghost" onClick={() => logout(true)}>Sign out</button>
          <PoweredBySection aiState={aiState} />
        </div>
      </aside>

      {/* Main Workspace */}
      <main className="main-pane">
        <header className="topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <button className="btn btn-sm mobile-only" onClick={() => setMobileNavOpen(true)}>☰</button>
            <h2>
              {nav === "chat" && (
                <>
                  Genie Autopilot{" "}
                  <span className="badge badge-accent" style={{ verticalAlign: "middle", marginLeft: 4 }}>
                    {aiState?.mode === "demo"
                      ? "Demo Mode"
                      : aiState?.mode === "byok"
                        ? aiState.active_provider
                        : aiState?.active_provider && aiState.active_provider !== "none"
                          ? aiState.active_provider
                          : "Default AI"}
                  </span>
                </>
              )}
              {nav === "explore" && "Explore Food"}
              {nav === "memory" && "Genie Memory"}
              {nav === "optimizer" && "AI Budget Optimizer"}
              {nav === "compare" && "Food Comparison"}
              {nav === "orders" && "My Orders"}
              {nav === "profile" && "Profile & Preferences"}
              {nav === "activity" && "Agent Activity Dashboard"}
              {nav === "settings" && "Settings"}
            </h2>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {liveStage && <span className="badge badge-accent">{liveStage}...</span>}
            {showRightPanel && (
              <button className="btn btn-sm mobile-only" onClick={() => setMobileCartOpen(true)}>
                🛒 {cart?.items.length || 0}
              </button>
            )}
          </div>
        </header>

        {offerDemoSwitch && nav === "chat" && (
          <div className="row wrap" style={{ padding: "8px 20px", background: "var(--warn-bg)", color: "var(--warn)", fontSize: "0.84rem" }}>
            <span>Live AI provider unavailable. Your conversation and cart are safe.</span>
            <button
              className="btn btn-sm btn-primary"
              onClick={async () => {
                try {
                  const next = await api.setAIMode("demo");
                  setAiState(next);
                  setOfferDemoSwitch(false);
                  await refreshWorkspace();
                  showToast("ok", "Switched explicitly to Demo Mode.");
                } catch {
                  showToast("err", "Unable to switch to Demo Mode.");
                }
              }}
            >
              Switch to Demo Mode
            </button>
          </div>
        )}

        {toast && (
          <div style={{ padding: "8px 20px", background: toast.kind === "ok" ? "var(--ok-bg)" : "var(--err-bg)", color: toast.kind === "ok" ? "var(--ok)" : "var(--err)", fontSize: "0.86rem", fontWeight: 600 }}>
            {toast.text}
          </div>
        )}

        {nav === "chat" && (
          <>
            <div className="scroll-body">
              <div className="chat-messages">
                {pendingApprovals.map((ap) => (
                  <ApprovalCard
                    key={ap.approval_id}
                    approval={ap}
                    onDecide={handleDecideApproval}
                    onEditCart={() => setMobileCartOpen(true)}
                  />
                ))}

                {messages.length === 0 ? (
                  <div className="card" style={{ marginTop: 18 }}>
                    <h3 style={{ marginTop: 0 }}>What are you craving today, {profile.name || "foodie"}?</h3>
                    <p className="muted">
                      Genie Autopilot discovers verified dishes over authenticated MCP tools, enforces your{" "}
                      <strong>{profile.diet}</strong> diet
                      {profile.allergens.length > 0 ? ` and avoids ${profile.allergens.join(", ")}` : ""}, and always asks for your approval before placing a simulated order.
                    </p>
                    <div className="prompt-chips">
                      {STARTER_PROMPTS.map((p) => (
                        <button key={p} className="chip" onClick={() => sendMessage(p)}>
                          {p}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  messages.map((m) => (
                    <div key={m.id} className={`msg msg-${m.role}`}>
                      <div className={`bubble bubble-${m.role}`}>
                        {m.content || (streaming && m.role === "assistant" ? "Thinking..." : "")}
                      </div>
                      {m.provider && (
                        <span className="muted" style={{ fontSize: "0.72rem" }}>
                          via {m.provider} ({m.model})
                        </span>
                      )}
                      {renderCards(m.cards, profile, handleAddDish, handleDecideApproval)}
                    </div>
                  ))
                )}
                <div ref={bottomRef} />
              </div>
            </div>

            <form className="chat-composer" onSubmit={handleSubmit}>
              <div className="composer-row">
                <input
                  className="input"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="Ask Genie: e.g. Find spicy veg food under ₹300 without peanuts..."
                  disabled={streaming}
                />
                {streaming ? (
                  <button type="button" className="btn btn-danger" onClick={() => abortRef.current?.abort()}>
                    Stop
                  </button>
                ) : (
                  <>
                    <button type="submit" className="btn btn-primary" disabled={!input.trim()}>
                      Send
                    </button>
                    {lastUserMsg && (
                      <button type="button" className="btn" onClick={() => sendMessage(lastUserMsg)}>
                        Retry
                      </button>
                    )}
                  </>
                )}
              </div>
            </form>
          </>
        )}

        {nav === "explore" && (
          <div className="scroll-body">
            <ExploreView profile={profile} onAddDish={handleAddDish} />
          </div>
        )}

        {nav === "memory" && (
          <div className="scroll-body">
            <MemoryView />
          </div>
        )}

        {nav === "optimizer" && (
          <div className="scroll-body">
            <BudgetOptimizerView profile={profile} onAddCombo={handleAddCombo} />
          </div>
        )}

        {nav === "compare" && (
          <div className="scroll-body">
            <ComparisonView onAddDish={handleAddDish} />
          </div>
        )}

        {nav === "orders" && (
          <div className="scroll-body">
            <OrdersView onApprovalDecided={refreshWorkspace} />
          </div>
        )}

        {nav === "profile" && (
          <div className="scroll-body">
            <ProfileView profile={profile} onUpdated={(p) => { setProfile(p); refreshWorkspace(); }} />
          </div>
        )}

        {nav === "activity" && (
          <div className="scroll-body">
            <ActivityPanel events={activity} metrics={activityMetrics} onRefresh={refreshWorkspace} />
          </div>
        )}

        {nav === "settings" && (
          <div className="scroll-body stack" style={{ maxWidth: 680 }}>
            <section className="card stack">
              <h3 style={{ margin: 0 }}>AI Provider Fallback Order</h3>
              <p className="muted" style={{ margin: 0 }}>
                Keys are read strictly from environment variables (never exposed in the browser).
              </p>
              {providers.map((p) => (
                <div key={p.name} className="row" style={{ borderBottom: "1px solid var(--border)", paddingBottom: 8 }}>
                  <span><strong>{p.rank}. {p.name}</strong> <span className="muted">({p.model})</span></span>
                  <span className={`badge ${p.configured ? "badge-ok" : "badge-warn"}`}>
                    {p.configured ? "Configured" : "Needs API key in .env"}
                  </span>
                </div>
              ))}
            </section>
            <section className="card stack">
              <h3 style={{ margin: 0 }}>P1 Intelligence Modules</h3>
              <p className="muted" style={{ margin: 0 }}>
                Phase 6 deterministic intelligence modules are active behind Genie Shield &amp; human approval.
                Live external LLM verification (Phase 5.1) and official 25+ AI intent evaluations (Phase 7) remain pending.
              </p>
              <div className="row wrap" style={{ justifyContent: "flex-start" }}>
                <span className="badge badge-ok">Genie Memory — Active</span>
                <span className="badge badge-ok">AI Budget Optimizer — Active</span>
                <span className="badge badge-ok">Genie Recovery — Active</span>
                <span className="badge badge-ok">Food Comparison — Active</span>
                <span className="badge badge-ok">Explainable AI — Active</span>
                <span className="badge badge-warn">Phase 5.1 Live AI — Pending</span>
                <span className="badge badge-warn">Phase 7 Evals — Pending</span>
              </div>
            </section>
          </div>
        )}
      </main>

      {/* Right Contextual Panel */}
      {showRightPanel && (
        <aside className={`right-panel ${mobileCartOpen ? "mobile-open" : ""}`}>
          <div className="row mobile-only">
            <strong>Cart &amp; Safety</strong>
            <button className="btn btn-sm" onClick={() => setMobileCartOpen(false)}>✕</button>
          </div>
          <SmartCartPanel
            cart={cart}
            profile={profile}
            pendingApproval={pendingApprovals[0] || null}
            onUpdateQty={handleUpdateQty}
            onRemove={handleRemove}
            onClear={handleClear}
            onPreviewOrder={handlePreviewOrder}
            onOpenActivity={() => { setNav("activity"); setMobileCartOpen(false); }}
            busy={cartBusy}
          />
        </aside>
      )}

      {/* Direct Cart Preview & High-Value Approval Modal */}
      {directPreview && (
        <div className="modal-backdrop" onClick={() => setDirectPreview(null)}>
          <div className="modal-box stack" onClick={(e) => e.stopPropagation()}>
            <h3 style={{ margin: 0 }}>Confirm Simulated Order</h3>
            <div className="muted">
              From <strong>{directPreview.restaurant_name}</strong> · ETA {directPreview.estimated_eta_minutes} min
            </div>
            <div className="stack" style={{ gap: 6 }}>
              {directPreview.items.map((it: any) => (
                <div key={it.dish_id} className="row">
                  <span>{it.quantity}× {it.dish_name}</span>
                  <span>₹{it.line_total_inr}</span>
                </div>
              ))}
              <div className="row" style={{ borderTop: "1px solid var(--border)", paddingTop: 8 }}>
                <strong>Total (simulated)</strong>
                <strong>₹{directPreview.total_inr}</strong>
              </div>
            </div>
            <div className="badge badge-warn" style={{ borderRadius: 8, padding: "6px 10px" }}>
              Simulated competition order — no real payment or delivery. Ingredient &amp; cross-contact data unavailable.
            </div>
            {directPreview.requires_high_value_confirmation && (
              <label style={{ display: "flex", gap: 10, alignItems: "flex-start", fontSize: "0.9rem" }}>
                <input
                  type="checkbox"
                  checked={directHVChecked}
                  onChange={(e) => setDirectHVChecked(e.target.checked)}
                />
                <span>
                  This order exceeds ₹2,000. I explicitly confirm placing this simulated order for ₹{directPreview.total_inr}.
                </span>
              </label>
            )}
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="btn" disabled={directBusy} onClick={() => setDirectPreview(null)}>Edit Cart</button>
              <button
                className="btn btn-primary"
                disabled={directBusy || (directPreview.requires_high_value_confirmation && !directHVChecked)}
                onClick={handleConfirmDirectPreview}
              >
                {directBusy ? "Placing..." : "Confirm Order"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
