export const gbp = (v: number | null | undefined, compact = false): string => {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const abs = Math.abs(v);
  const s = compact && abs >= 1000
    ? `£${(abs / 1000).toLocaleString("en-GB", { maximumFractionDigits: abs >= 100000 ? 0 : 1 })}k`
    : `£${abs.toLocaleString("en-GB", { maximumFractionDigits: 0 })}`;
  return v < 0 ? `-${s}` : s;
};

export const pct = (v: number | null | undefined, dp = 1): string =>
  v === null || v === undefined ? "—" : `${v.toFixed(dp)}%`;

export const label = (s: string | null | undefined): string =>
  (s ?? "").replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

export const dateTime = (s: string | null | undefined): string =>
  s ? new Date(s).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "—";
