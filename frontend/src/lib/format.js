const nf = new Intl.NumberFormat();

export const num = (n) => (n == null ? "–" : nf.format(n));

export function compact(n) {
  if (n == null) return "–";
  return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(n);
}

export function hours(ms) {
  if (!ms) return "0";
  const h = ms / 3_600_000;
  return h >= 100 ? nf.format(Math.round(h)) : h.toFixed(h >= 10 ? 0 : 1);
}

export function duration(ms) {
  if (!ms) return "0 min";
  const minutes = Math.round(ms / 60_000);
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${nf.format(h)} h ${m} min` : `${nf.format(h)} h`;
}

export function trackTime(ms) {
  const s = Math.round((ms || 0) / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export const pct = (x, digits = 0) => (x == null ? "–" : `${(x * 100).toFixed(digits)}%`);

export function dateLabel(ms, opts = { day: "numeric", month: "short", year: "numeric" }) {
  if (!ms) return "–";
  return new Date(ms).toLocaleDateString(undefined, opts);
}

export function timeLabel(ms) {
  return new Date(ms).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

export function relative(ms) {
  if (!ms) return "never";
  const diff = ms - Date.now();
  const abs = Math.abs(diff);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (abs < 60_000) return diff < 0 ? "just now" : "in under a minute";
  if (abs < 3_600_000) return rtf.format(Math.round(diff / 60_000), "minute");
  if (abs < 86_400_000) return rtf.format(Math.round(diff / 3_600_000), "hour");
  return rtf.format(Math.round(diff / 86_400_000), "day");
}

export function change(current, previous) {
  if (previous == null || !previous) return null;
  return (current - previous) / previous;
}

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function hourLabel(h) {
  const d = new Date(2000, 0, 1, h);
  return d.toLocaleTimeString(undefined, { hour: "numeric" });
}
