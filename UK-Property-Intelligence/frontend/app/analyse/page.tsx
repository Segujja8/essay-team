"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError, type ManualProperty, type Strategy } from "@/lib/api";

const STRATEGIES: [Strategy, string][] = [
  ["buy_to_let", "Buy-to-let"], ["brr", "BRR"], ["flip", "Flip"], ["hmo", "HMO"], ["residential", "Residential"],
];
const TYPES = ["terraced", "semi_detached", "detached", "flat", "maisonette", "bungalow"];
const TENURES = ["", "freehold", "leasehold", "share_of_freehold", "ownership"];
const METHODS = ["", "private_treaty", "auction", "modern_auction"];

type Form = Record<string, string>;
const NUMERIC = ["bedrooms", "floor_area_sqm", "lease_years_remaining", "asking_price", "monthly_rent", "refurb_cost",
  "post_refurb_value", "service_charge_annual", "ground_rent_annual"];

function toProperty(f: Form, refurb: boolean | null): ManualProperty {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(f)) {
    const t = v.trim();
    if (t === "") continue;
    out[k] = NUMERIC.includes(k) ? Number(t) : t;
  }
  if (refurb !== null) out.needs_refurbishment = refurb;
  return out as unknown as ManualProperty;
}

export default function AnalysePage() {
  const router = useRouter();
  const [f, setF] = useState<Form>({ property_type: "terraced", postcode: "", asking_price: "" });
  const [strategy, setStrategy] = useState<Strategy>("buy_to_let");
  const [refurb, setRefurb] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: { target: { value: string } }) => setF((p) => ({ ...p, [k]: e.target.value }));
  const text = (k: string, label: string, props: Record<string, unknown> = {}) => (
    <label className="field">{label}<input value={f[k] ?? ""} onChange={set(k)} {...props} /></label>
  );
  const number = (k: string, label: string, props: Record<string, unknown> = {}) =>
    text(k, label, { type: "number", min: 0, ...props });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.analyseProperty(toProperty(f, refurb), strategy);
      const row = res.results[0];
      if (row) router.push(`/property/${row.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Analyse a property</h1>
      <p className="muted small">
        Enter a property you have found (from a portal, an auction catalogue or an agent). The tool values it from
        nearby sold prices, runs the numbers and checks flood, planning and other risks using the data sources
        configured on the <Link href="/providers">Data sources</Link> page. Leave anything you don&apos;t know blank:
        it will be reported as missing, never guessed.
      </p>
      <form className="card" onSubmit={submit}>
        <h2>The property</h2>
        <div className="row">
          {text("address", "Address", { placeholder: "e.g. 12 Example Street, Leeds", style: { minWidth: 260 } })}
          {text("postcode", "Postcode *", { required: true, placeholder: "e.g. LS4 2BB" })}
          {number("asking_price", "Asking / guide price £ *", { required: true, min: 1 })}
          <label className="field">Type *
            <select value={f.property_type} onChange={set("property_type")}>
              {TYPES.map((t) => <option key={t} value={t}>{t.replace(/_/g, " ")}</option>)}
            </select>
          </label>
          {number("bedrooms", "Bedrooms")}
          {number("floor_area_sqm", "Floor area (sq m)", { step: 0.1 })}
          <label className="field">Tenure
            <select value={f.tenure ?? ""} onChange={set("tenure")}>
              {TENURES.map((t) => <option key={t} value={t}>{t ? t.replace(/_/g, " ") : "unknown"}</option>)}
            </select>
          </label>
          {number("lease_years_remaining", "Lease years left")}
          <label className="field">Sale method
            <select value={f.sale_method ?? ""} onChange={set("sale_method")}>
              {METHODS.map((t) => <option key={t} value={t}>{t ? t.replace(/_/g, " ") : "unknown"}</option>)}
            </select>
          </label>
          {text("epc_rating", "EPC rating", { maxLength: 1, placeholder: "A–G", style: { width: 70 } })}
          <label className="field">Needs refurbishment?
            <select value={refurb === null ? "" : String(refurb)}
              onChange={(e) => setRefurb(e.target.value === "" ? null : e.target.value === "true")}>
              <option value="">unknown</option><option value="true">yes</option><option value="false">no</option>
            </select>
          </label>
        </div>

        <h2 style={{ marginTop: 18 }}>Your own figures (optional)</h2>
        <p className="muted small">These override estimates and are labelled as your input in the report.</p>
        <div className="row">
          {number("monthly_rent", "Monthly rent £")}
          {number("service_charge_annual", "Service charge £/yr")}
          {number("ground_rent_annual", "Ground rent £/yr")}
          {number("refurb_cost", "Refurb cost £")}
          {number("post_refurb_value", "Value after refurb £")}
        </div>
        <label className="field" style={{ marginTop: 10 }}>Legal pack or lease text (optional, pasted)
          <textarea rows={4} value={f.legal_pack_text ?? ""} onChange={set("legal_pack_text")}
            placeholder="Paste special conditions, lease terms or searches to check for risks" />
        </label>

        <div className="row" style={{ marginTop: 14 }}>
          <label className="field">Strategy
            <select value={strategy} onChange={(e) => setStrategy(e.target.value as Strategy)}>
              {STRATEGIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <span style={{ flex: 1 }} />
          <button type="submit" disabled={busy}>{busy ? "Analysing (live data can take ~20s)…" : "Analyse"}</button>
        </div>
        {error ? <p role="alert" className="small" style={{ color: "var(--critical)" }}>⚠ {error}</p> : null}
      </form>
    </>
  );
}
