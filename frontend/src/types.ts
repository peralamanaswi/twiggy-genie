export type DietType = "veg" | "nonveg" | "jain" | "eggetarian";

export interface Profile {
  user_id: string;
  email: string;
  name: string | null;
  delivery_address: string | null;
  city: string;
  address_lat: number | null;
  address_lng: number | null;
  diet: DietType;
  allergens: string[];
  default_budget: number | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: "bearer";
  profile: Profile;
}

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  distance_km: number | null;
  estimated_eta_minutes: number | null;
}

export interface Dish {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes: number | null;
}

export interface CartItem {
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  quantity: number;
  unit_price_inr: number;
  line_total_inr: number;
  prep_minutes: number;
}

export interface Cart {
  cart_id: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  version: number;
  items: CartItem[];
  subtotal_inr: number;
  delivery_fee_inr: number;
  total_inr: number;
  estimated_eta_minutes: number | null;
  distance_km: number | null;
  budget_inr: number | null;
}

export interface PendingApproval {
  approval_id: string;
  conversation_id: string | null;
  action_type: "place_order" | "cancel_order";
  status: string;
  cart_version: number | null;
  total_inr: number | null;
  requires_high_value_approval: boolean;
  high_value_approved: boolean;
  high_value_threshold_inr: number;
  target_order_id: string | null;
  summary: Record<string, any>;
  expires_at: string;
  executed_order_id: string | null;
}

export interface OrderItem {
  dish_id: string;
  dish_name: string;
  unit_price_inr: number;
  quantity: number;
  line_total_inr: number;
}

export interface Order {
  order_id: string;
  restaurant_id: string;
  status: string;
  subtotal_inr: number;
  delivery_fee_inr: number;
  total_inr: number;
  delivery_address: string;
  eta_minutes: number;
  placed_at: string;
  cancelled_at: string | null;
  cancellation_reason: string | null;
  items: OrderItem[];
  simulated_order: boolean;
}

export interface OrderTracking {
  order_id: string;
  restaurant_id: string;
  status: string;
  timeline: { status: string; at: string; reached: boolean }[];
  eta_minutes: number;
  placed_at: string;
  cancelled_at: string | null;
  can_cancel: boolean;
  simulated_order: boolean;
}

export interface ChatCard {
  type: "restaurants" | "menu" | "cart" | "approval" | "order_status" | "recovery" | "optimizer" | "comparison";
  [key: string]: any;
}

export interface ExplanationData {
  summary: string;
  verified_facts: string[];
  calculations: string[];
  user_preferences: string[];
  ranking_factors: string[];
  missing_information: string[];
}

export interface ExplicitPreferences {
  personalization_enabled: boolean;
  favorite_cuisines: string[];
  favorite_restaurant_ids: string[];
  favorite_dish_ids: string[];
  disliked_terms: string[];
  preferred_spice_level: number | null;
  preferred_min_price: number | null;
  preferred_max_price: number | null;
  typical_notes: string | null;
  updated_at: string | null;
}

export interface MemoryData {
  explicit_preferences: ExplicitPreferences;
  observed_order_history: {
    order_count: number;
    top_cuisines: { cuisine: string; orders: number }[];
    top_restaurants: { id: string; name: string; orders: number }[];
    recent_dishes: { id: string; name: string; times_ordered: number }[];
  };
  suggested_preferences: {
    field: string;
    value: string;
    reason: string;
  }[];
  safety_note: string;
}

export interface OptimizerComboItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price_inr: number;
  line_total_inr: number;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  rating: number;
  eta_minutes: number;
  explanation: ExplanationData;
}

export interface OptimizerCombo {
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    rating: number;
    is_open: boolean;
  };
  items: OptimizerComboItem[];
  total_inr: number;
  remaining_budget_inr: number;
  avg_rating: number;
  estimated_eta_minutes: number;
  distance_km: number | null;
  score: number;
  matched_preferences: string[];
  validation: {
    diet_ok: boolean;
    allergen_tags_clear: boolean;
    restaurant_open: boolean;
    within_budget: boolean;
  };
  explanation_note: string;
}

export interface BudgetOptimizeResult {
  budget_inr: number;
  max_items: number;
  city?: string;
  results: OptimizerCombo[];
  combinations_evaluated: number;
  restaurants_scanned: number;
  duration_ms: number;
  weights: Record<string, number>;
  personalization_applied?: boolean;
  message: string;
  missing_information: string;
}

export interface ComparisonEntry {
  id: string;
  name: string;
  city?: string;
  cuisine?: string;
  restaurant_id?: string;
  restaurant_name?: string;
  price?: number;
  price_band?: number;
  min_dish_price?: number;
  rating: number;
  veg_type?: string;
  jain_friendly?: boolean;
  spice_level?: number;
  allergens?: string[];
  eta_minutes: number;
  distance_km: number | null;
  is_open?: boolean;
  restaurant_open?: boolean;
  eligible: boolean;
  blockers: string[];
  labels: string[];
  score: number | null;
  matched_preferences?: string[];
  explanation?: ExplanationData;
}

export interface ComparisonResult {
  kind: "dishes" | "restaurants";
  weights: Record<string, number>;
  score_disclaimer: string;
  budget_inr?: number | null;
  items: ComparisonEntry[];
  missing_information: string;
}

export interface RecoveryResult {
  category: string;
  error_code: string;
  requires_user_approval?: boolean;
  message: string;
  alternatives: any[];
}

export interface ActivityMetrics {
  total_events: number;
  tool_executions: number;
  guardrail_rejections: number;
  recovery_attempts: number;
  recoveries_with_alternatives: number;
  budget_optimizations: number;
  comparisons: number;
  memory_reads: number;
  provider_fallbacks: number;
  approvals_requested: number;
  avg_tool_duration_ms: number | null;
  avg_optimization_duration_ms: number | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  cards?: ChatCard[];
  provider?: string | null;
  model?: string | null;
  created_at?: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ActivityEvent {
  id?: string;
  request_id?: string;
  stage: string;
  event_type: string;
  payload: Record<string, any>;
  created_at?: string;
}

export interface ProviderInfo {
  rank: number;
  name: string;
  model: string;
  configured: boolean;
}

export type OperatingMode = "demo" | "default" | "byok";

export type AIProviderStatusCode =
  | "not_configured"
  | "connected"
  | "active"
  | "invalid_credentials"
  | "rate_limited"
  | "quota_exhausted"
  | "temporarily_unavailable"
  | "verification_pending"
  | "demo_active";

export interface AIProviderEntry {
  name: "gemini" | "groq" | "openrouter" | "demo";
  label: string;
  key_url: string | null;
  models: string[];
  model: string;
  status: AIProviderStatusCode;
  source: "byok" | "server" | "builtin" | "none";
  expires_at: string | null;
  last_tested_at: string | null;
  last_error: string | null;
}

export interface AIConnectState {
  mode: OperatingMode;
  server_default_mode: string;
  active_provider: string;
  active_model: string;
  providers: AIProviderEntry[];
  credential_storage_note: string;
}
