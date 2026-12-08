// Typed client for the UK Property Intelligence REST API.
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Strategy = "buy_to_let" | "flip" | "brr" | "hmo" | "residential";

export interface Summary {
  provider: string;
  provider_listing_id: string;
  address: string;
  postcode: string;
  nation: string;
  property_type: string;
  bedrooms: number | null;
  tenure: string;
  sale_method: string;
  asking_price: number;
  fair_value: number | null;
  value_low: number | null;
  value_high: number | null;
  valuation_confidence: number;
  discount_pct: number | null;
  monthly_rent: number | null;
  rent_status?: string;
  gross_yield_pct: number | null;
  net_yield_pct: number | null;
  monthly_cash_flow: number | null;
  pessimistic_monthly_cash_flow: number | null;
  cash_on_cash_pct: number | null;
  total_cash_required: number;
  flip_profit: number | null;
  risk_score: number;
  score: number;
  confidence: number;
  strategy: Strategy;
  price_reduction_pct: number | null;
  flags: string[];
  top_risks: string[];
  missing: string[];
  synthetic: boolean;
}

export interface AnalysisRow {
  id: string;
  run_id: string | null;
  property_id: string;
  rank: number | null;
  created_at: string;
  summary: Summary;
}

export interface Run {
  id: string;
  saved_search_id: string | null;
  status: string;
  started_at: string;
  finished_at: string | null;
  n_results: number;
  excluded_counts: Record<string, number>;
  provider_errors: { provider: string; error: string }[];
  synthetic: boolean;
  criteria: Record<string, unknown>;
}

export interface SearchCriteria {
  min_price?: number | null;
  max_price?: number | null;
  postcode?: string | null;
  location_text?: string | null;
  radius_miles: number;
  property_types: string[];
  min_bedrooms?: number | null;
  max_bedrooms?: number | null;
  tenures: string[];
  min_gross_yield_pct?: number | null;
  min_discount_pct?: number | null;
  strategy: Strategy;
  include_auctions: boolean;
  auctions_only: boolean;
  refurbishment_only: boolean;
}

export interface SavedSearch {
  id: string;
  name: string;
  criteria: SearchCriteria;
  interval_minutes: number | null;
  alert_min_score: number | null;
  alert_min_price_drop_pct: number | null;
  active: boolean;
  last_run_at: string | null;
}

export interface Alert {
  id: string;
  saved_search_id: string | null;
  analysis_id: string | null;
  alert_type: string;
  message: string;
  created_at: string;
  read_at: string | null;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      msg = body?.error?.message ?? JSON.stringify(body?.detail ?? body);
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("json") ? res.json() : res.text()) as Promise<T>;
}

export interface ManualProperty {
  address?: string | null;
  postcode: string;
  property_type: string;
  bedrooms?: number | null;
  floor_area_sqm?: number | null;
  tenure?: string | null;
  lease_years_remaining?: number | null;
  asking_price: number;
  sale_method?: string | null;
  epc_rating?: string | null;
  needs_refurbishment?: boolean | null;
  monthly_rent?: number | null;
  refurb_cost?: number | null;
  post_refurb_value?: number | null;
  service_charge_annual?: number | null;
  ground_rent_annual?: number | null;
  legal_pack_text?: string | null;
}

export const api = {
  analyseProperty: (property: ManualProperty, strategy: Strategy) =>
    req<{ run: Run; results: AnalysisRow[] }>("/api/v1/properties/analyse", {
      method: "POST",
      body: JSON.stringify({ property, strategy }),
    }),
  runSearch: (criteria: SearchCriteria) =>
    req<{ run: Run; results: AnalysisRow[] }>("/api/v1/searches/run", {
      method: "POST",
      body: JSON.stringify({ criteria }),
    }),
  latest: (sort = "score") => req<AnalysisRow[]>(`/api/v1/analyses?sort=${sort}`),
  runs: () => req<Run[]>("/api/v1/runs?limit=1"),
  run: (id: string) => req<{ run: Run; results: AnalysisRow[] }>(`/api/v1/runs/${id}`),
  analysis: (id: string) => req<{ id: string; property_id: string; report: Report }>(`/api/v1/analyses/${id}`),
  history: (pid: string) => req<PropertyHistory>(`/api/v1/properties/${pid}/history`),
  savedSearches: () => req<SavedSearch[]>("/api/v1/saved-searches"),
  createSaved: (body: Partial<SavedSearch> & { name: string; criteria: SearchCriteria }) =>
    req<SavedSearch>("/api/v1/saved-searches", { method: "POST", body: JSON.stringify(body) }),
  runSaved: (id: string) =>
    req<{ run: Run; results: AnalysisRow[] }>(`/api/v1/saved-searches/${id}/run`, { method: "POST" }),
  deleteSaved: (id: string) => req<void>(`/api/v1/saved-searches/${id}`, { method: "DELETE" }),
  alerts: () => req<Alert[]>("/api/v1/alerts"),
  readAlert: (id: string) => req<Alert>(`/api/v1/alerts/${id}/read`, { method: "POST" }),
  providers: () => req<{ configured: Record<string, string>; catalogue: ProviderInfo[] }>("/api/v1/providers"),
  exportUrl: (runId: string) => `${API_URL}/api/v1/runs/${runId}/export.csv`,
  markdownUrl: (id: string) => `${API_URL}/api/v1/analyses/${id}/report.md`,
};

export interface ProviderInfo {
  key: string;
  name: string;
  capabilities: string[];
  status: "functional" | "implemented_unverified" | "not_implemented";
  coverage: string[];
  licence: string;
  homepage: string | null;
  requires_credentials: boolean;
  synthetic: boolean;
  notes: string;
}

export interface PropertyHistory {
  property: { id: string; address: string; postcode: string; is_synthetic: boolean };
  listings: { provider: string; prices: { price: number; observed_at: string; source: string }[] }[];
  analyses: { id: string; created_at: string; score: number; confidence: number; asking_price: number }[];
  data_points: {
    field: string;
    value: number | string | null;
    status: string;
    source: string;
    retrieved_at: string;
    confidence: number;
    note: string | null;
  }[];
}

// The report is large and evolves with the engine; keep it loosely typed at the edges.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Report = Record<string, any>;
