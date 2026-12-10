import { useEffect, useRef, useState } from "react";

export function Logo({ size = 28, animated = false }) {
  const bars = [
    [0, 13, 8, 10],
    [10, 4, 8, 28],
    [20, 10, 8, 15],
    [30, 7, 8, 22],
    [40, 13, 8, 10],
  ];
  return (
    <svg className={`logo ${animated ? "logo--animated" : ""}`} width={size * 1.4} height={size} viewBox="0 0 48 36" aria-hidden="true">
      {bars.map(([x, y, w, h], i) => (
        <rect key={i} x={x} y={y} width={w} height={h} rx={4} style={{ animationDelay: `${i * 0.12}s` }} />
      ))}
    </svg>
  );
}

const ICONS = {
  overview: "M3 13h4v8H3zM10 8h4v13h-4zM17 3h4v18h-4z",
  top: "M7 4h10v4a5 5 0 0 1-10 0V4zM5 4h2v2a2 2 0 0 1-2-2zM19 4h-2v2a2 2 0 0 0 2-2zM12 13v4M8 21h8M9 17h6",
  patterns: "M3 3h4v4H3zM10 3h4v4h-4zM17 3h4v4h-4zM3 10h4v4H3zM10 10h4v4h-4zM17 10h4v4h-4zM3 17h4v4H3zM10 17h4v4h-4zM17 17h4v4h-4z",
  history: "M12 7v5l3 2M21 12a9 9 0 1 1-3-6.7M21 4v4h-4",
  data: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6",
  sync: "M20 11a8 8 0 0 0-14.3-4.9L4 8M4 4v4h4M4 13a8 8 0 0 0 14.3 4.9L20 16M20 20v-4h-4",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5",
  external: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
  upload: "M12 16V4M7 9l5-5 5 5M4 20h16",
  calendar: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  chevron: "M6 9l6 6 6-6",
  warning: "M12 4l9 16H3zM12 10v4M12 17v.01",
  check: "M5 12l5 5 9-10",
  logout: "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
};

export function Icon({ name, size = 18, ...rest }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      <path d={ICONS[name]} />
    </svg>
  );
}

export function Artwork({ src, name, size = 44, round = false }) {
  const [failed, setFailed] = useState(false);
  const initials = (name || "?").replace(/[^\p{L}\p{N} ]/gu, "").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const style = { width: size, height: size, borderRadius: round ? "50%" : Math.max(6, size / 8) };
  if (!src || failed) {
    return (
      <div className="art art--empty" style={{ ...style, fontSize: size / 2.8 }} aria-hidden="true">
        {initials || "♪"}
      </div>
    );
  }
  return <img className="art" src={src} alt="" loading="lazy" style={style} onError={() => setFailed(true)} />;
}

export function Card({ title, kicker, action, children, className = "", ...rest }) {
  return (
    <section className={`card ${className}`} {...rest}>
      {(title || action) && (
        <header className="card__head">
          <div>
            {kicker && <p className="kicker">{kicker}</p>}
            {title && <h2 className="card__title">{title}</h2>}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  );
}

export function Segmented({ options, value, onChange, size = "md", label }) {
  return (
    <div className={`segmented segmented--${size}`} role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} className={value === o.value ? "is-active" : ""} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Skeleton({ h = 16, w = "100%", r = 8, style }) {
  return <div className="skeleton" style={{ height: h, width: w, borderRadius: r, ...style }} />;
}

export function Empty({ title, children, action }) {
  return (
    <div className="empty">
      <Logo size={22} />
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function ErrorNote({ error, onRetry }) {
  if (!error) return null;
  return (
    <div className="note note--error" role="alert">
      <Icon name="warning" />
      <span>{error.message || String(error)}</span>
      {onRetry && (
        <button className="btn btn--ghost btn--sm" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Delta({ value, label }) {
  if (value == null || !Number.isFinite(value)) return null;
  const up = value >= 0;
  return (
    <span className={`delta ${up ? "delta--up" : "delta--down"}`} title={label ? `vs ${label}` : undefined}>
      {up ? "▲" : "▼"} {Math.abs(value * 100).toFixed(Math.abs(value) < 0.1 ? 1 : 0)}%
    </span>
  );
}

// Width-aware container for charts.
export function useWidth() {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!ref.current) return undefined;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, width];
}
