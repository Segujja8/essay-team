"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type Alert, type SavedSearch } from "@/lib/api";
import { dateTime, label } from "@/lib/format";

export default function SavedPage() {
  const [saved, setSaved] = useState<SavedSearch[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([api.savedSearches(), api.alerts()])
      .then(([s, a]) => { setSaved(s); setAlerts(a); })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  const run = async (id: string) => {
    setBusy(id);
    try { await api.runSaved(id); load(); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };
  const remove = async (id: string) => {
    if (!window.confirm("Delete this saved search and its alerts?")) return;
    await api.deleteSaved(id); load();
  };
  const read = async (id: string) => { await api.readAlert(id); load(); };

  return (
    <>
      {error ? <div className="banner error">{error}</div> : null}
      <div className="card">
        <h2>Saved searches</h2>
        {saved.length === 0 ? <p className="muted">None yet. Use “Save search” on the dashboard.</p> : (
          <table>
            <thead><tr><th>Name</th><th>Area</th><th>Strategy</th><th>Scan interval</th><th>Last run</th><th /></tr></thead>
            <tbody>{saved.map((s) => (
              <tr key={s.id}>
                <td>{s.name}{s.active ? "" : <span className="chip">paused</span>}</td>
                <td>{s.criteria.postcode || "All"} ({s.criteria.radius_miles} mi)</td>
                <td>{label(s.criteria.strategy)}</td>
                <td>{s.interval_minutes ? `every ${s.interval_minutes / 60} h` : "manual"}</td>
                <td>{dateTime(s.last_run_at)}</td>
                <td className="num">
                  <button disabled={busy === s.id} onClick={() => run(s.id)}>{busy === s.id ? "Running…" : "Run now"}</button>{" "}
                  <button className="secondary" onClick={() => remove(s.id)}>Delete</button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        )}
        <p className="small muted">Scheduled scans run in the Celery worker; each run records price history and raises
          price-reduction and opportunity alerts.</p>
      </div>
      <div className="card">
        <h2>Alerts</h2>
        {alerts.length === 0 ? <p className="muted">No alerts.</p> : (
          <table>
            <thead><tr><th>When</th><th>Type</th><th>Message</th><th /></tr></thead>
            <tbody>{alerts.map((a) => (
              <tr key={a.id} style={{ opacity: a.read_at ? 0.6 : 1 }}>
                <td className="small">{dateTime(a.created_at)}</td>
                <td><span className="chip">{label(a.alert_type)}</span></td>
                <td>{a.analysis_id ? <Link href={`/property/${a.analysis_id}`}>{a.message}</Link> : a.message}</td>
                <td className="num">{a.read_at ? "" : <button className="secondary" onClick={() => read(a.id)}>Mark read</button>}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </>
  );
}
