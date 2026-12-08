"use client";

import { useEffect, useState } from "react";
import { SearchForm } from "@/components/SearchForm";
import { ResultsTable } from "@/components/ResultsTable";
import { SyntheticBanner, Tile } from "@/components/ui";
import { api, type AnalysisRow, type Run, type SearchCriteria } from "@/lib/api";
import { dateTime, label } from "@/lib/format";

export default function Dashboard() {
  const [rows, setRows] = useState<AnalysisRow[]>([]);
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    api.runs().then(async (runs) => {
      if (runs[0]) {
        const r = await api.run(runs[0].id);
        setRun(r.run);
        setRows(r.results);
      }
    }).catch((e) => setError(`Cannot reach the API: ${e.message}`));
  }, []);

  const search = async (c: SearchCriteria) => {
    setBusy(true); setError(null); setNotice(null);
    try {
      const r = await api.runSearch(c);
      setRun(r.run); setRows(r.results);
    } catch (e) {
      setError((e as Error).message);
    } finally { setBusy(false); }
  };

  const save = async (c: SearchCriteria) => {
    const name = window.prompt("Name this saved search", `${c.postcode || "All areas"} – ${label(c.strategy)}`);
    if (!name) return;
    try {
      await api.createSaved({ name, criteria: c, interval_minutes: 1440 });
      setNotice(`Saved "${name}" (daily scan). Manage it under Saved searches.`);
    } catch (e) { setError((e as Error).message); }
  };

  const excluded = run ? Object.entries(run.excluded_counts) : [];
  const withYield = rows.filter((r) => r.summary.gross_yield_pct !== null).length;
  return (
    <>
      <SyntheticBanner show={!!run?.synthetic} />
      {error ? <div className="banner error">{error}</div> : null}
      {notice ? <div className="banner">{notice}</div> : null}
      <SearchForm onSubmit={search} busy={busy} onSave={save} />
      {run ? (
        <div className="grid-tiles" style={{ marginBottom: 16 }}>
          <Tile label="Properties ranked" value={run.n_results} sub={`Run ${dateTime(run.finished_at)}`} />
          <Tile label="Strategy" value={label(String(run.criteria.strategy ?? ""))} />
          <Tile label="With rent estimate" value={`${withYield} / ${rows.length}`} sub="others: yield unknown" />
          <Tile label="Excluded" value={excluded.reduce((a, [, n]) => a + n, 0)}
            sub={excluded.map(([k, n]) => `${label(k)}: ${n}`).join(" · ") || "none"} />
        </div>
      ) : null}
      {run?.provider_errors?.length ? (
        <div className="banner error">Provider errors: {run.provider_errors.map((p) => `${p.provider}: ${p.error}`).join("; ")}</div>
      ) : null}
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
          <h2 style={{ margin: 0 }}>Ranked opportunities</h2>
          {run ? <a href={api.exportUrl(run.id)}>Export CSV</a> : null}
        </div>
        <p className="small muted" style={{ marginTop: 0 }}>
          Score 0–100 uses configurable weights for the selected strategy. Confidence reflects how much of the input
          data is known and reliable; missing data lowers both and is never treated as low risk.
        </p>
        <ResultsTable rows={rows} />
      </div>
    </>
  );
}
