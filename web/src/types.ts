export interface UserProfile {
  id: string;
  email: string;
  name: string;
  city: string;
  address: string;
  lat: number;
  lng: number;
  diet: 'veg' | 'jain' | 'eggetarian' | 'nonveg';
  allergens: string[];
  budget: number;
  default_budget: number;
}

export interface CartItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  prep_minutes: number;
  safe_for_profile: boolean;
  blocked_reason?: string | null;
}

export interface Cart {
  empty: boolean;
  cart_id?: string;
  version?: number;
  restaurant?: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    is_open: boolean;
    rating: number;
    distance_km: number;
    travel_minutes: number;
  } | null;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  eta_minutes?: number | null;
  user_budget?: number;
  over_budget?: boolean;
  budget_delta?: number;
  requires_high_value_confirm?: boolean;
  high_value_threshold?: number;
  all_items_safe?: boolean;
  safety_issues?: string[];
}

export interface ToolTraceEntry {
  tool: string;
  args: Record<string, any>;
  summary: string;
  latency_ms: number;
  ok: boolean;
  guardrail_blocked?: boolean;
  guardrail_code?: string | null;
  injection_detected?: boolean;
}

export interface OrderPreview {
  confirmation_id: string;
  expires_at: string;
  delivery_address: string;
  restaurant: { id: string; name: string; city: string; cuisine: string };
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  eta_minutes: number;
  over_budget: boolean;
  budget_delta: number;
  requires_high_value_confirm: boolean;
  warnings: string[];
}

export interface OrderRecord {
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED';
  delivery_address: string;
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  eta_minutes: number;
  cancellable: boolean;
  items: { dish_id: string; name: string; quantity: number; unit_price: number; line_total: number }[];
  events: { status: string; note: string; timestamp: string }[];
  created_at: string;
}

export interface ChatMsg {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  tool_trace?: ToolTraceEntry[];
  preview?: OrderPreview | null;
  order?: OrderRecord | null;
  meta?: Record<string, any>;
  streaming?: boolean;
}

export interface SuggestionsData {
  time_slot: { slot: string; label: string; cuisines: string[]; prompt: string };
  weather: { temp_c: number; condition: string; suggestion: string; source: string };
  usuals: {
    dish_id: string;
    dish_name: string;
    restaurant_id: string;
    restaurant_name: string;
    price: number;
    times_ordered: number;
    prompt: string;
  }[];
  contextual_picks: {
    dish_id: string;
    dish_name: string;
    restaurant_name: string;
    price: number;
    rating: number;
    spice_level: number;
    prompt: string;
  }[];
  quick_prompts: string[];
}
