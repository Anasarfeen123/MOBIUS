const nf0 = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 3 });
const twoDecimals = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 2 });
const nf3 = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 3 });

/** Typographic minus for negatives (U+2212): the same width as "+", and not read as a hyphen. */
const minus = (s: string) => s.replace(/^-/, "\u2212");

/** kg CO2e → "12,345 kg" or "12.3 t" when large. */
export function mass(kg: number, opts: { unit?: "auto" | "kg" | "t" } = {}): string {
  const unit = opts.unit ?? "auto";
  if (unit === "t" || (unit === "auto" && Math.abs(kg) >= 10_000)) return `${minus(nf1.format(kg / 1000))} t`;
  return `${minus(nf0.format(kg))} kg`;
}

export function tonnes(kg: number): string {
  return minus(nf1.format(kg / 1000));
}

const nf4 = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 4 });

/** Auto precision: whole numbers from 1,000; up to 4 decimals below 1 so 0.675 stays 0.675. */
export function num(v: number, digits?: number): string {
  if (digits === 0) return nf0.format(v);
  if (digits === 1) return nf1.format(v);
  if (digits === 2) return twoDecimals.format(v);
  if (digits === 3) return nf3.format(v);
  const a = Math.abs(v);
  if (a >= 1000) return nf0.format(v);
  if (a < 1) return nf4.format(v);
  return nf2.format(v);
}

export function km(v: number): string {
  return `${nf0.format(v)} km`;
}

export function pct(share: number, digits = 1): string {
  return `${(share * 100).toFixed(digits)}%`;
}

export function signed(kg: number): string {
  const s = mass(Math.abs(kg));
  if (kg > 0) return `+${s}`;
  if (kg < 0) return `−${s}`;
  return s;
}

/** Compact axis ticks: 0 / 5K / 10K, or 0 / 2.5 / 5 (t). */
export function compact(v: number): string {
  const a = Math.abs(v);
  if (a >= 1_000_000) return `${+(v / 1_000_000).toFixed(1)}M`;
  if (a >= 10_000) return `${+(v / 1000).toFixed(0)}K`;
  if (a >= 1000) return `${+(v / 1000).toFixed(1)}K`;
  return `${+v.toFixed(2)}`;
}

export function shortHash(h: string): string {
  return h.length > 12 ? `${h.slice(0, 8)}…${h.slice(-4)}` : h;
}
