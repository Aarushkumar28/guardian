import { PERCENT } from "./constants";
export function money(
  n: number | null | undefined,
  fractionDigits = 0,
): string {
  return typeof n === "number" && Number.isFinite(n)
    ? new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        minimumFractionDigits: fractionDigits,
        maximumFractionDigits: fractionDigits,
      }).format(n)
    : "Unavailable";
}
export function percent(n: number): string {
  return Number.isFinite(n)
    ? `${(n * PERCENT).toFixed(1)}%`
    : "No allocated risk limit";
}
export function number(n: number | null | undefined): string {
  return n == null || !Number.isFinite(n)
    ? "N/A"
    : new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 }).format(n);
}
export function rho(n: number): string {
  return Number.isFinite(n) ? n.toFixed(3) : "N/A";
}
export function interval(values: [number, number] | null | undefined): string {
  return values ? `[${rho(values[0])}, ${rho(values[1])}]` : "N/A";
}
export function utc(value: string): string {
  const d = new Date(value);
  return Number.isNaN(d.getTime())
    ? value
    : `${d.toISOString().replace("T", " ").replace(".000Z", " UTC")}`;
}
export function hours(n: number): string {
  return `${number(Math.abs(n))} h ${n < 0 ? "after" : "before"} peak close`;
}
export function isEmpty(items: unknown[]): boolean {
  return items.length === 0;
}
