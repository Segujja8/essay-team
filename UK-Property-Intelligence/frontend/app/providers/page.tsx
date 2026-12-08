"use client";

import { useEffect, useState } from "react";
import { api, type ProviderInfo } from "@/lib/api";
import { label } from "@/lib/format";

const STATUS: Record<ProviderInfo["status"], { text: string; color: string; icon: string }> = {
  functional: { text: "Functional", color: "var(--good)", icon: "✓" },
  implemented_unverified: { text: "Implemented, not verified live", color: "var(--warning)", icon: "!" },
  not_implemented: { text: "Not implemented", color: "var(--unknown)", icon: "–" },
};

export default function ProvidersPage() {
  const [data, setData] = useState<{ configured: Record<string, string>; catalogue: ProviderInfo[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.providers().then(setData).catch((e) => setError(e.message)); }, []);
  if (error) return <div className="banner error">{error}</div>;
  if (!data) return <p className="muted">Loading…</p>;
  return (
    <>
      <div className="card">
        <h2>Active configuration</h2>
        <div className="chips">{Object.entries(data.configured).map(([k, v]) =>
          <span key={k} className="chip">{label(k)}: {v || "none"}</span>)}</div>
      </div>
      <div className="card">
        <h2>Data source catalogue</h2>
        <p className="small muted">Only sources marked Functional have been tested end to end. “Implemented, not verified
          live” adapters follow published API documentation and pass fixture tests but have not been run against the live
          service. Not-implemented sources need a licence or further work.</p>
        <table>
          <thead><tr><th>Source</th><th>Status</th><th>Provides</th><th>Coverage</th><th>Licence / notes</th></tr></thead>
          <tbody>{data.catalogue.map((p) => {
            const s = STATUS[p.status];
            return (
              <tr key={p.key}>
                <td><strong>{p.name}</strong><div className="small muted">{p.key}{p.requires_credentials ? " · needs credentials" : ""}</div></td>
                <td><span className="badge"><span className="dot" style={{ background: s.color }} aria-hidden />
                  <span aria-hidden>{s.icon}</span> {s.text}</span></td>
                <td className="small">{p.capabilities.join(", ")}</td>
                <td className="small">{p.coverage.map(label).join(", ")}</td>
                <td className="small">{p.licence}{p.notes ? <div className="muted">{p.notes}</div> : null}
                  {p.homepage ? <div><a href={p.homepage} target="_blank" rel="noreferrer">{p.homepage}</a></div> : null}</td>
              </tr>
            );
          })}</tbody>
        </table>
      </div>
    </>
  );
}
