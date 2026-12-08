"use client";

import { useState } from "react";
import type { SearchCriteria, Strategy } from "@/lib/api";

export const DEFAULT_CRITERIA: SearchCriteria = {
  postcode: "",
  radius_miles: 5,
  min_price: null,
  max_price: null,
  property_types: [],
  min_bedrooms: null,
  max_bedrooms: null,
  tenures: [],
  min_gross_yield_pct: null,
  min_discount_pct: null,
  strategy: "buy_to_let",
  include_auctions: true,
  auctions_only: false,
  refurbishment_only: false,
};

const STRATEGIES: [Strategy, string][] = [
  ["buy_to_let", "Buy-to-let"], ["brr", "BRR"], ["flip", "Flip"], ["hmo", "HMO"], ["residential", "Residential"],
];
const TYPES = ["detached", "semi_detached", "terraced", "flat", "bungalow", "maisonette"];
const TENURES = ["freehold", "leasehold", "share_of_freehold", "ownership"];

const num = (s: string) => (s.trim() === "" ? null : Number(s));

export function SearchForm({ onSubmit, busy, onSave }: {
  onSubmit: (c: SearchCriteria) => void;
  busy: boolean;
  onSave?: (c: SearchCriteria) => void;
}) {
  const [c, setC] = useState<SearchCriteria>(DEFAULT_CRITERIA);
  const set = <K extends keyof SearchCriteria>(k: K, v: SearchCriteria[K]) => setC((p) => ({ ...p, [k]: v }));
  const toggle = (k: "property_types" | "tenures", v: string) =>
    set(k, c[k].includes(v) ? c[k].filter((x) => x !== v) : [...c[k], v]);
  const clean = (): SearchCriteria => ({ ...c, postcode: c.postcode?.trim() || null });

  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); onSubmit(clean()); }}>
      <h2>Search</h2>
      <div className="row">
        <label className="field">Postcode<input value={c.postcode ?? ""} placeholder="e.g. ZZ1 1AA"
          onChange={(e) => set("postcode", e.target.value)} /></label>
        <label className="field">Radius (miles)<input type="number" min={0.5} max={50} step={0.5}
          value={c.radius_miles} onChange={(e) => set("radius_miles", Number(e.target.value))} /></label>
        <label className="field">Min price £<input type="number" min={0} value={c.min_price ?? ""}
          onChange={(e) => set("min_price", num(e.target.value))} /></label>
        <label className="field">Max price £<input type="number" min={0} value={c.max_price ?? ""}
          onChange={(e) => set("max_price", num(e.target.value))} /></label>
        <label className="field">Min beds<input type="number" min={0} value={c.min_bedrooms ?? ""}
          onChange={(e) => set("min_bedrooms", num(e.target.value))} /></label>
        <label className="field">Max beds<input type="number" min={0} value={c.max_bedrooms ?? ""}
          onChange={(e) => set("max_bedrooms", num(e.target.value))} /></label>
        <label className="field">Min gross yield %<input type="number" step={0.1} value={c.min_gross_yield_pct ?? ""}
          onChange={(e) => set("min_gross_yield_pct", num(e.target.value))} /></label>
        <label className="field">Min discount %<input type="number" step={0.5} value={c.min_discount_pct ?? ""}
          onChange={(e) => set("min_discount_pct", num(e.target.value))} /></label>
        <label className="field">Strategy
          <select value={c.strategy} onChange={(e) => set("strategy", e.target.value as Strategy)}>
            {STRATEGIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <span className="small muted">Type:</span>
        {TYPES.map((t) => (
          <label key={t} className="small"><input type="checkbox" checked={c.property_types.includes(t)}
            onChange={() => toggle("property_types", t)} /> {t.replace(/_/g, " ")}</label>
        ))}
        <span className="small muted" style={{ marginLeft: 12 }}>Tenure:</span>
        {TENURES.map((t) => (
          <label key={t} className="small"><input type="checkbox" checked={c.tenures.includes(t)}
            onChange={() => toggle("tenures", t)} /> {t.replace(/_/g, " ")}</label>
        ))}
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <label className="small"><input type="checkbox" checked={c.include_auctions}
          onChange={(e) => set("include_auctions", e.target.checked)} /> Include auctions</label>
        <label className="small"><input type="checkbox" checked={c.auctions_only}
          onChange={(e) => set("auctions_only", e.target.checked)} /> Auctions only</label>
        <label className="small"><input type="checkbox" checked={c.refurbishment_only}
          onChange={(e) => set("refurbishment_only", e.target.checked)} /> Refurbishment only</label>
        <span style={{ flex: 1 }} />
        {onSave ? <button type="button" className="secondary" disabled={busy} onClick={() => onSave(clean())}>
          Save search</button> : null}
        <button type="submit" disabled={busy}>{busy ? "Analysing…" : "Run search"}</button>
      </div>
    </form>
  );
}
