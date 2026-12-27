import type {
  ActivityEvent,
  ActivityMetrics,
  AIConnectState,
  AuthResponse,
  BudgetOptimizeResult,
  Cart,
  ComparisonResult,
  ConversationSummary,
  Dish,
  MemoryData,
  OperatingMode,
  Order,
  OrderTracking,
  PendingApproval,
  Profile,
  ProviderInfo,
  RecoveryResult,
  Restaurant,
} from "./types";

const TOKEN_KEY = "twiggy_genie_token";

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore storage errors
  }
}

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  auth = true
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (auth) {
    const token = getStoredToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let code = "http_error";
    try {
      const body = await res.json();
      if (body?.error?.message) message = body.error.message;
      if (body?.error?.code) code = body.error.code;
      else if (typeof body?.detail === "string") message = body.detail;
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(res.status, code, message);
  }
  return (await res.json()) as T;
}

export const api = {
  // Auth & Profile
  signup: (payload: Record<string, unknown>) =>
    apiFetch<AuthResponse>("/api/auth/signup", { method: "POST", body: JSON.stringify(payload) }, false),
  login: (email: string, password: string) =>
    apiFetch<AuthResponse>("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }, false),
  getProfile: () => apiFetch<Profile>("/api/profile"),
  updateProfile: (payload: Record<string, unknown>) =>
    apiFetch<Profile>("/api/profile", { method: "PATCH", body: JSON.stringify(payload) }),

  // Providers & Genie AI Connect (Demo / Default / BYOK)
  logout: () => apiFetch<{ logged_out: boolean }>("/api/auth/logout", { method: "POST" }),
  listProviders: () => apiFetch<{ providers: ProviderInfo[] }>("/api/llm/providers", {}, false),
  getAIStatus: () => apiFetch<AIConnectState>("/api/ai/status"),
  setAIMode: (mode: OperatingMode) =>
    apiFetch<AIConnectState>("/api/ai/mode", { method: "POST", body: JSON.stringify({ mode }) }),
  connectAIProvider: (payload: {
    provider: "gemini" | "groq" | "openrouter";
    model: string;
    api_key: string;
    consent_test_request: boolean;
  }) =>
    apiFetch<{ connection: { ok: boolean; message: string; latency_ms?: number }; state: AIConnectState }>(
      "/api/ai/connect",
      { method: "POST", body: JSON.stringify(payload) }
    ),
  disconnectAIProvider: (provider?: "gemini" | "groq" | "openrouter") =>
    apiFetch<AIConnectState>("/api/ai/disconnect", {
      method: "POST",
      body: JSON.stringify(provider ? { provider } : {}),
    }),

  // Catalog
  searchRestaurants: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) qs.set(k, String(v));
    });
    return apiFetch<{ items: Restaurant[]; total: number; page: number; page_size: number }>(
      `/api/restaurants?${qs.toString()}`,
      {},
      false
    );
  },
  getMenu: (restaurantId: string, params: Record<string, string | number | boolean | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) qs.set(k, String(v));
    });
    return apiFetch<{ restaurant: Restaurant; dishes: Dish[]; total: number }>(
      `/api/restaurants/${encodeURIComponent(restaurantId)}/menu?${qs.toString()}`,
      {},
      false
    );
  },

  // Cart
  getCart: () => apiFetch<Cart>("/api/cart"),
  addToCart: (dishId: string, quantity = 1, budgetOverrideInr?: number) =>
    apiFetch<Cart>("/api/cart/items", {
      method: "POST",
      headers: { "Idempotency-Key": `ui-add-${dishId}-${Date.now()}` },
      body: JSON.stringify({
        dish_id: dishId,
        quantity,
        ...(budgetOverrideInr ? { budget_override_inr: budgetOverrideInr } : {}),
      }),
    }),
  updateCartItem: (dishId: string, quantity: number) =>
    apiFetch<Cart>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),
  removeCartItem: (dishId: string) =>
    apiFetch<Cart>(`/api/cart/items/${encodeURIComponent(dishId)}`, { method: "DELETE" }),
  clearCart: () => apiFetch<Cart>("/api/cart", { method: "DELETE" }),

  // Orders & Approvals
  previewOrder: () =>
    apiFetch<{
      cart_id: string;
      cart_version: number;
      restaurant_id: string;
      restaurant_name: string;
      items: Cart["items"];
      total_inr: number;
      estimated_eta_minutes: number;
      delivery_address: string;
      confirmation_id: string;
      confirmation_expires_at: string;
      requires_high_value_confirmation: boolean;
    }>("/api/orders/preview", { method: "POST", body: JSON.stringify({}) }),
  placeOrderDirect: (confirmationId: string, confirmHighValue: boolean, idemKey: string) =>
    apiFetch<Order>("/api/orders", {
      method: "POST",
      headers: { "Idempotency-Key": idemKey },
      body: JSON.stringify({
        confirmation_id: confirmationId,
        confirm_high_value: confirmHighValue,
      }),
    }),
  listOrders: () => apiFetch<Order[]>("/api/orders"),
  trackOrder: (orderId: string) => apiFetch<OrderTracking>(`/api/orders/${orderId}/tracking`),
  createCancelApproval: (orderId: string, reason?: string) =>
    apiFetch<{ approval: PendingApproval }>("/api/approvals/cancel-order", {
      method: "POST",
      body: JSON.stringify({ order_id: orderId, reason }),
    }),
  listPendingApprovals: () => apiFetch<{ approvals: PendingApproval[] }>("/api/approvals/pending"),
  decideApproval: (approvalId: string, decision: "approve" | "reject", confirmHighValue = false) =>
    apiFetch<{ approval: PendingApproval; order: Order | null }>(
      `/api/approvals/${approvalId}/decide`,
      {
        method: "POST",
        body: JSON.stringify({ decision, confirm_high_value: confirmHighValue }),
      }
    ),

  // Conversations & Activity
  listConversations: () => apiFetch<{ conversations: ConversationSummary[] }>("/api/conversations"),
  getConversation: (id: string) =>
    apiFetch<{ id: string; title: string; messages: any[] }>(`/api/conversations/${id}`),
  deleteConversation: (id: string) =>
    apiFetch<{ deleted: boolean }>(`/api/conversations/${id}`, { method: "DELETE" }),
  listActivity: (conversationId?: string) => {
    const qs = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
    return apiFetch<{ events: ActivityEvent[] }>(`/api/activity${qs}`);
  },
  getActivityMetrics: (conversationId?: string) => {
    const qs = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
    return apiFetch<ActivityMetrics>(`/api/activity/metrics${qs}`);
  },

  // Phase 6 — P1 Intelligence Services
  getMemory: () => apiFetch<MemoryData>("/api/memory"),
  updateMemory: (payload: Record<string, unknown>) =>
    apiFetch<MemoryData>("/api/memory", { method: "PATCH", body: JSON.stringify(payload) }),
  deleteMemoryField: (fieldName: string) =>
    apiFetch<MemoryData>(`/api/memory/${encodeURIComponent(fieldName)}`, { method: "DELETE" }),
  clearMemory: () => apiFetch<MemoryData>("/api/memory", { method: "DELETE" }),
  optimizeBudget: (payload: {
    budget_inr: number;
    max_items: number;
    city?: string;
    cuisine?: string;
    restaurant_id?: string;
    max_eta_minutes?: number;
    preferred_spice_level?: number;
    limit?: number;
  }) =>
    apiFetch<BudgetOptimizeResult>("/api/optimizer/budget", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  compareDishes: (dishIds: string[], budgetInr?: number) =>
    apiFetch<ComparisonResult>("/api/compare/dishes", {
      method: "POST",
      body: JSON.stringify({ dish_ids: dishIds, ...(budgetInr ? { budget_inr: budgetInr } : {}) }),
    }),
  compareRestaurants: (restaurantIds: string[]) =>
    apiFetch<ComparisonResult>("/api/compare/restaurants", {
      method: "POST",
      body: JSON.stringify({ restaurant_ids: restaurantIds }),
    }),
  suggestRecovery: (payload: { error_code: string; restaurant_id?: string; budget_inr?: number }) =>
    apiFetch<RecoveryResult>("/api/recovery/suggest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

export async function streamChat(
  message: string,
  conversationId: string | null,
  onEvent: (eventType: string, data: Record<string, any>) => void,
  signal: AbortSignal
): Promise<void> {
  const token = getStoredToken();
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      message,
      ...(conversationId ? { conversation_id: conversationId } : {}),
    }),
    signal,
  });

  if (!res.ok) {
    let msg = `Chat request failed (${res.status})`;
    try {
      const errBody = await res.json();
      msg = errBody?.error?.message || msg;
    } catch {
      // ignore
    }
    throw new ApiError(res.status, "chat_error", msg);
  }
  if (!res.body) return;

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIdx: number;
    while ((sepIdx = buffer.indexOf("\n\n")) !== -1) {
      const rawFrame = buffer.slice(0, sepIdx);
      buffer = buffer.slice(sepIdx + 2);
      let eventType = "message";
      let dataLine = "";
      for (const line of rawFrame.split("\n")) {
        if (line.startsWith("event: ")) eventType = line.slice(7).trim();
        else if (line.startsWith("data: ")) dataLine += line.slice(6);
      }
      if (dataLine) {
        try {
          onEvent(eventType, JSON.parse(dataLine));
        } catch {
          // ignore malformed SSE frame
        }
      }
    }
  }
}
