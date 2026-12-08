"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import type { AnalysisRow, Summary } from "@/lib/api";
import { gbp, label, pct } from "@/lib/format";
import { Meter, Signed } from "./ui";

type Key = "score" | "confidence" | "discount_pct" | "gross_yield_pct" | "monthly_cash_flow" | "asking_price" | "risk_score";
const COLS: [Key, string][] = [
  ["score", "Score"], ["confidence", "Confidence"], ["asking_price", "Asking"], ["discount_pct", "Discount"],
  ["gross_yield_pct", "Gross yield"], ["monthly_cash_flow", "Cash flow /mo"], ["risk_score", "Risk score"],
];

export function ResultsTable({ rows }: { rows: AnalysisRow[] }) {
  const router = useRouter();
  const [sort, setSort] = useState<Key>("score");
  const [desc, setDesc] = useState(true);
  const sorted = useMemo(() => {
    const val = (s: Summary) => s[sort] as number | null;
    return [...rows].sort((a, b) => {
      const x = val(a.summary), y = val(b.summary);
      if (x === null) return 1;
      if (y === null) return -1;
      return desc ? y - x : x - y;
    });
  }, [rows, sort, desc]);
  const click = (k: Key) => (k === sort ? setDesc(!desc) : (setSort(k), setDesc(k !== "asking_price")));

  if (!rows.length) return <p className="muted">No results. Run a search to analyse properties.</p>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Property</th>
            {COLS.map(([k, l]) => (
              <th key={k} className={`sortable ${k === "score" || k === "confidence" ? "" : "num"}`}
                onClick={() => click(k)} aria-sort={k === sort ? (desc ? "descending" : "ascending") : "none"}>
                {l}{k === sort ? (desc ? " ↓" : " ↑") : ""}
              </th>
            ))}
            <th>Fair value</th>
            <th>Notes</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((r, i) => {
            const s = r.summary;
            return (
              <tr key={r.id} className="clickable" style={{ cursor: "pointer" }}
                onClick={() => router.push(`/property/${r.id}`)}>
                <td className="num muted">{i + 1}</td>
                <td>
                  <div><strong>{s.address}</strong></div>
                  <div className="small muted">{s.postcode} · {s.bedrooms ?? "?"} bed {label(s.property_type)} ·{" "}
                    {label(s.tenure)}{s.sale_method === "auction" ? " · Auction" : ""}</div>
                </td>
                <td><Meter value={s.score} label="Investment score" /></td>
                <td><Meter value={s.confidence} label="Data confidence" /></td>
                <td className="num">{gbp(s.asking_price)}</td>
                <td className="num"><Signed v={s.discount_pct}>{pct(s.discount_pct)}</Signed></td>
                <td className="num">{pct(s.gross_yield_pct)}</td>
                <td className="num"><Signed v={s.monthly_cash_flow}>{gbp(s.monthly_cash_flow)}</Signed></td>
                <td className="num">{s.risk_score.toFixed(0)}</td>
                <td className="small">{s.fair_value ? `${gbp(s.fair_value, true)} (${gbp(s.value_low, true)}–${gbp(s.value_high, true)})` : <span className="muted">insufficient comps</span>}</td>
                <td>
                  <div className="chips">
                    {s.synthetic ? <span className="chip">synthetic</span> : null}
                    {s.price_reduction_pct ? <span className="chip">reduced {pct(s.price_reduction_pct)}</span> : null}
                    {s.top_risks.slice(0, 2).map((t) => <span key={t} className="chip">{t}</span>)}
                    {s.missing.length ? <span className="chip" title={s.missing.join(", ")}>
                      {s.missing.length} missing</span> : null}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
