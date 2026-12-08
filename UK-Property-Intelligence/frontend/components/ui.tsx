import type { ReactNode } from "react";

/** Score meter: accent fill on a lighter track of the same hue; the number is always printed. */
export function Meter({ value, label }: { value: number; label?: string }) {
  const v = Math.max(0, Math.min(100, value));
  return (
    <span className="meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={v}
      aria-label={label ?? "score"} title={`${label ?? "Score"}: ${v.toFixed(1)} / 100`}>
      <span className="track"><span className="fill" style={{ width: `${v}%` }} /></span>
      <span className="num">{v.toFixed(0)}</span>
    </span>
  );
}

const SEVERITY: Record<string, { color: string; icon: string; text: string }> = {
  none: { color: "var(--good)", icon: "✓", text: "None found" },
  low: { color: "var(--good)", icon: "•", text: "Low" },
  medium: { color: "var(--warning)", icon: "!", text: "Medium" },
  high: { color: "var(--serious)", icon: "▲", text: "High" },
  critical: { color: "var(--critical)", icon: "✕", text: "Critical" },
  unknown: { color: "var(--unknown)", icon: "?", text: "Unknown" },
};

/** Risk severity: status colour always paired with an icon and a text label. */
export function SeverityBadge({ severity }: { severity: string | null }) {
  const s = SEVERITY[severity ?? "none"] ?? SEVERITY.unknown;
  return (
    <span className="badge">
      <span className="dot" style={{ background: s.color }} aria-hidden />
      <span aria-hidden>{s.icon}</span> {s.text}
    </span>
  );
}

const DATA_STATUS: Record<string, string> = {
  verified: "Verified",
  reported: "Reported (unverified)",
  estimated: "Estimated",
  user_input: "User input",
  missing: "Missing",
  synthetic: "Synthetic",
};

export function DataStatus({ status }: { status: string }) {
  return <span className="chip" title="Data status">{DATA_STATUS[status] ?? status}</span>;
}

export function Tile({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="tile">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub ? <div className="small muted">{sub}</div> : null}
    </div>
  );
}

export function SyntheticBanner({ show }: { show: boolean }) {
  if (!show) return null;
  return (
    <div className="banner" role="status">
      <strong>Synthetic demo data.</strong> These results come from the mock provider. Addresses, prices, rents and
      sales are fictional (postcode area ZZ) and are for development only.
    </div>
  );
}

export function Signed({ v, children }: { v: number | null | undefined; children: ReactNode }) {
  if (v === null || v === undefined) return <span className="muted">—</span>;
  return <span className={v >= 0 ? "pos" : "neg"}>{children}</span>;
}
