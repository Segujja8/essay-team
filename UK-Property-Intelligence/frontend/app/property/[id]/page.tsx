"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { DataStatus, Meter, SeverityBadge, Signed, SyntheticBanner, Tile } from "@/components/ui";
import { api, type PropertyHistory, type Report } from "@/lib/api";
import { dateTime, gbp, label, pct } from "@/lib/format";

const SCENARIOS = ["optimistic", "realistic", "pessimistic"] as const;
const FIN_ROWS: [string, string, (v: number | null) => string][] = [
  ["Total cash required", "total_cash_required", (v) => gbp(v)],
  ["Transaction tax", "transaction_tax", (v) => gbp(v)],
  ["Loan", "loan_amount", (v) => gbp(v)],
  ["Mortgage rate", "mortgage_rate_pct", (v) => pct(v, 2)],
  ["Monthly mortgage", "monthly_mortgage_payment", (v) => gbp(v)],
  ["Monthly rent", "monthly_rent", (v) => gbp(v)],
  ["Annual operating costs", "annual_operating_cost_total", (v) => gbp(v)],
  ["Monthly cash flow", "monthly_cash_flow", (v) => gbp(v)],
  ["Gross yield", "gross_yield_pct", (v) => pct(v, 2)],
  ["Net yield", "net_yield_pct", (v) => pct(v, 2)],
  ["Cash-on-cash", "cash_on_cash_pct", (v) => pct(v, 2)],
  ["Break-even rent", "break_even_monthly_rent", (v) => gbp(v)],
  ["Break-even interest rate", "break_even_interest_rate_pct", (v) => pct(v, 2)],
  ["Break-even void (weeks/yr)", "break_even_void_weeks", (v) => (v === null ? "—" : v.toFixed(1))],
  ["Stress ICR", "icr_at_stress_pct", (v) => pct(v, 0)],
  ["Flip profit", "flip_profit", (v) => gbp(v)],
  ["Flip ROI", "flip_roi_pct", (v) => pct(v)],
  ["BRR cash left in deal", "brr_cash_left_in_deal", (v) => gbp(v)],
];

export default function PropertyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [rep, setRep] = useState<Report | null>(null);
  const [hist, setHist] = useState<PropertyHistory | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.analysis(id).then((a) => {
      setRep(a.report);
      return api.history(a.property_id).then(setHist);
    }).catch((e) => setError(e.message));
  }, [id]);

  if (error) return <div className="banner error">{error}</div>;
  if (!rep) return <p className="muted">Loading…</p>;
  const s = rep.summary, v = rep.valuation, r = rep.rent, f = rep.finance, sc = rep.score;
  const comps = (v.comparables as Report[]).filter((c) => !c.excluded);
  const excluded = (v.comparables as Report[]).filter((c) => c.excluded);

  return (
    <>
      <p><Link href="/">← Dashboard</Link> · <a href={api.markdownUrl(id)}>Markdown report</a></p>
      <SyntheticBanner show={rep.synthetic} />
      <h1 style={{ margin: "0 0 4px", fontSize: 22 }}>{s.address}</h1>
      <p className="muted" style={{ marginTop: 0 }}>{s.postcode} · {s.bedrooms ?? "?"} bed {label(s.property_type)} ·{" "}
        {label(s.tenure)} · {label(s.sale_method)} · {label(s.nation)}</p>

      <div className="grid-tiles" style={{ marginBottom: 16 }}>
        <Tile label="Investment score" value={<Meter value={s.score} />} sub={`Strategy: ${label(s.strategy)}`} />
        <Tile label="Data confidence" value={<Meter value={s.confidence} />} />
        <Tile label="Asking price" value={gbp(s.asking_price)}
          sub={s.price_reduction_pct ? `Reduced ${pct(s.price_reduction_pct)}` : undefined} />
        <Tile label="Fair value" value={gbp(s.fair_value)}
          sub={s.fair_value ? `${gbp(s.value_low)} – ${gbp(s.value_high)}` : "insufficient comparables"} />
        <Tile label="Discount to fair value" value={<Signed v={s.discount_pct}>{pct(s.discount_pct)}</Signed>} />
        <Tile label="Gross yield (realistic)" value={pct(s.gross_yield_pct)} />
        <Tile label="Cash flow /mo (realistic)" value={<Signed v={s.monthly_cash_flow}>{gbp(s.monthly_cash_flow)}</Signed>}
          sub={`Pessimistic: ${gbp(s.pessimistic_monthly_cash_flow)}`} />
        <Tile label="Total cash required" value={gbp(s.total_cash_required)} />
      </div>

      <div className="card">
        <h2>Summary</h2>
        <pre className="explain">{rep.explanation.text}</pre>
        <p className="small muted">Explanation method: {rep.explanation.method}. {rep.disclaimer}</p>
      </div>

      <div className="two-col">
        <div className="card">
          <h2>Score breakdown</h2>
          <table>
            <thead><tr><th>Component</th><th className="num">Weight</th><th className="num">Score</th>
              <th className="num">Points</th><th className="num">Confidence</th></tr></thead>
            <tbody>
              {(sc.components as Report[]).map((c) => (
                <tr key={c.component} title={c.explanation}>
                  <td>{label(c.component)}<div className="small muted">{c.metric} = {c.metric_value === null ? "missing" : typeof c.metric_value === "number" ? Number(c.metric_value.toFixed(2)) : String(c.metric_value)}</div></td>
                  <td className="num">{c.weight.toFixed(0)}%</td>
                  <td className="num">{c.score === null ? <span className="neg">missing</span> : c.score.toFixed(0)}</td>
                  <td className="num">{c.points.toFixed(1)}</td>
                  <td className="num">{(c.confidence * 100).toFixed(0)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
          {(sc.caps_applied as string[]).map((c) => <p key={c} className="small">⚠ {c}</p>)}
        </div>
        <div className="card">
          <h2>Rent</h2>
          {s.rent_status === "user_input" ? (
            <p><strong>{gbp(s.monthly_rent)}</strong> /month used in the model <DataStatus status="user_input" /></p>
          ) : null}
          <h3>Market rent estimate</h3>
          <p><strong>{gbp(r.monthly_rent.value)}</strong> /month {r.low ? `(range ${gbp(r.low)} – ${gbp(r.high)})` : ""}
            {" "}<DataStatus status={r.monthly_rent.status} /></p>
          <p className="small muted">{r.n_evidence} observations · source {r.monthly_rent.source} · confidence{" "}
            {(r.monthly_rent.confidence * 100).toFixed(0)}%</p>
          {(r.flags as string[]).map((x) => <p key={x} className="small">⚠ {x}</p>)}
          <h3 style={{ marginTop: 16 }}>Transaction tax ({f.tax_breakdown.name})</h3>
          <p>{gbp(f.tax_breakdown.total)} <span className="small muted">rates from {f.tax_breakdown.rates_effective_from}</span></p>
          {(f.tax_breakdown.warnings as string[]).map((w) => <p key={w} className="small">⚠ {w}</p>)}
        </div>
      </div>

      <div className="card">
        <h2>Financial scenarios</h2>
        {f.missing_inputs.length ? <p className="neg small">Missing inputs: {f.missing_inputs.join(", ")} — affected
          metrics are shown as “—” or flagged, never guessed.</p> : null}
        <table>
          <thead><tr><th>Metric</th>{SCENARIOS.map((x) => <th key={x} className="num">{label(x)}</th>)}</tr></thead>
          <tbody>
            {FIN_ROWS.filter(([, k]) => SCENARIOS.some((x) => f.scenarios[x][k] !== null)).map(([l, k, fmt]) => (
              <tr key={k}><td>{l}</td>{SCENARIOS.map((x) => <td key={x} className="num">{fmt(f.scenarios[x][k])}</td>)}</tr>
            ))}
          </tbody>
        </table>
        <details style={{ marginTop: 12 }}>
          <summary>Cost lines and sources (realistic)</summary>
          <table>
            <thead><tr><th>Item</th><th className="num">Amount</th><th>Frequency</th><th>Status</th><th>Source / note</th></tr></thead>
            <tbody>
              {[...f.scenarios.realistic.upfront_costs, ...f.scenarios.realistic.annual_operating_costs].map((li: Report) => (
                <tr key={li.name + li.frequency}><td>{label(li.name)}</td><td className="num">{gbp(li.amount)}</td>
                  <td>{li.frequency}</td><td><DataStatus status={li.status} /></td>
                  <td className="small muted">{li.source}{li.note ? ` — ${li.note}` : ""}</td></tr>
              ))}
            </tbody>
          </table>
        </details>
        {Array.from(new Set(SCENARIOS.flatMap((x) => f.scenarios[x].warnings as string[]))).map((w) =>
          <p key={w} className="small">⚠ {w}</p>)}
      </div>

      <div className="card">
        <h2>Risks</h2>
        <p className="small muted">Risk score {rep.risk.risk_score} / 100 · data coverage {(rep.risk.coverage * 100).toFixed(0)}%.
          Unknown items are penalised.</p>
        <table>
          <thead><tr><th>Check</th><th>Finding</th><th>Severity</th><th>Data</th><th>Action</th></tr></thead>
          <tbody>
            {(rep.risk.items as Report[]).map((i, n) => (
              <tr key={n}><td>{label(i.check)}</td><td>{i.title}<div className="small muted">{i.detail}</div></td>
                <td><SeverityBadge severity={i.severity} /></td><td><DataStatus status={i.status} /></td>
                <td className="small">{i.action ?? ""}</td></tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h2>Comparable sales</h2>
        <p className="small muted">Method {v.method} · {v.n_used} used within {v.search_radius_miles} miles /{" "}
          {v.lookback_months} months · confidence {(v.confidence * 100).toFixed(0)}%
          {v.price_per_sqm ? ` · £${v.price_per_sqm.toLocaleString("en-GB")}/sqm` : ""}</p>
        {(v.flags as string[]).map((x) => <p key={x} className="small">⚠ {x}</p>)}
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead><tr><th>Address</th><th>Date</th><th className="num">Price</th><th className="num">HPI-adjusted</th>
              <th className="num">£/sqm</th><th className="num">Beds</th><th className="num">Distance</th>
              <th className="num">Weight</th><th>Source</th></tr></thead>
            <tbody>
              {comps.map((c) => (
                <tr key={c.transaction_id}><td>{c.address}<div className="small muted">{c.postcode} · {label(c.property_type)}</div></td>
                  <td>{c.date}</td><td className="num">{gbp(c.price)}</td><td className="num">{gbp(c.adjusted_price)}</td>
                  <td className="num">{c.price_per_sqm ?? "—"}</td><td className="num">{c.bedrooms ?? "—"}</td>
                  <td className="num">{c.distance_miles !== null ? `${c.distance_miles} mi` : "—"}</td>
                  <td className="num">{c.weight}</td><td className="small">{c.source}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        {excluded.length ? <p className="small muted">{excluded.length} outlier(s) excluded.</p> : null}
      </div>

      {hist ? (
        <div className="card">
          <h2>History &amp; provenance</h2>
          <h3>Asking price history</h3>
          <ul>
            {hist.listings.flatMap((l) => l.prices.map((p, n) => (
              <li key={l.provider + n}>{dateTime(p.observed_at)} — {gbp(p.price)} <span className="muted small">({p.source})</span></li>
            )))}
          </ul>
          <h3>Analyses over time</h3>
          <ul>{hist.analyses.map((a) => <li key={a.id}>{dateTime(a.created_at)} — score {a.score.toFixed(1)},
            confidence {a.confidence.toFixed(1)}, asking {gbp(a.asking_price)}</li>)}</ul>
          <details>
            <summary>Data point ledger ({hist.data_points.length})</summary>
            <table>
              <thead><tr><th>Field</th><th className="num">Value</th><th>Status</th><th>Source</th><th>Retrieved</th><th className="num">Confidence</th></tr></thead>
              <tbody>{hist.data_points.map((d, n) => (
                <tr key={n}><td>{d.field}</td><td className="num">{d.value ?? "—"}</td><td><DataStatus status={d.status} /></td>
                  <td className="small">{d.source}</td><td className="small">{dateTime(d.retrieved_at)}</td>
                  <td className="num">{(d.confidence * 100).toFixed(0)}%</td></tr>
              ))}</tbody>
            </table>
          </details>
        </div>
      ) : null}
    </>
  );
}
