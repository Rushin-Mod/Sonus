// Date ranges are sent as local calendar dates (YYYY-MM-DD, inclusive).

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export const PRESETS = [
  { id: "7d", label: "7 days" },
  { id: "4w", label: "4 weeks" },
  { id: "6m", label: "6 months" },
  { id: "ytd", label: "This year" },
  { id: "12m", label: "12 months" },
  { id: "all", label: "All time" },
];

export function resolveRange(sel) {
  const today = new Date();
  const back = (days) => {
    const d = new Date(today);
    d.setDate(d.getDate() - days);
    return d;
  };
  switch (sel.id) {
    case "7d":
      return { start: iso(back(6)), end: iso(today) };
    case "4w":
      return { start: iso(back(27)), end: iso(today) };
    case "6m": {
      const d = new Date(today);
      d.setMonth(d.getMonth() - 6);
      d.setDate(d.getDate() + 1);
      return { start: iso(d), end: iso(today) };
    }
    case "12m": {
      const d = new Date(today);
      d.setFullYear(d.getFullYear() - 1);
      d.setDate(d.getDate() + 1);
      return { start: iso(d), end: iso(today) };
    }
    case "ytd":
      return { start: `${today.getFullYear()}-01-01`, end: iso(today) };
    case "custom":
      return { start: sel.start || null, end: sel.end || null };
    default:
      return { start: null, end: null };
  }
}

export function rangeLabel(sel) {
  if (sel.id !== "custom") return PRESETS.find((p) => p.id === sel.id)?.label ?? "All time";
  const fmt = (s) => (s ? new Date(`${s}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "…");
  return `${fmt(sel.start)} – ${fmt(sel.end)}`;
}

export function previousLabel(sel) {
  return {
    "7d": "previous 7 days",
    "4w": "previous 4 weeks",
    "6m": "previous 6 months",
    "12m": "previous 12 months",
    ytd: "same span before",
    custom: "previous period",
  }[sel.id];
}

export const todayIso = () => iso(new Date());
