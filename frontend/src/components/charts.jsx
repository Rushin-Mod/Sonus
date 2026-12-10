import { useState } from "react";
import { WEEKDAYS, duration, hourLabel, num, pct } from "../lib/format";
import { useWidth } from "./ui";

function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

function bucketLabel(iso, bucket, long = false) {
  const d = new Date(`${iso}T00:00`);
  if (bucket === "month") return d.toLocaleDateString(undefined, long ? { month: "long", year: "numeric" } : { month: "short" });
  if (bucket === "week") return long ? `Week of ${d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}` : d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
  return d.toLocaleDateString(undefined, long ? { weekday: "short", day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" });
}

// Pill-shaped bars echoing the Sonus logo. One series, one axis.
export function TimelineChart({ points, bucket, metric = "hours", height = 240 }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null);
  const values = points.map((p) => (metric === "hours" ? p.ms_played / 3_600_000 : p.plays));
  const max = niceMax(Math.max(0, ...values));
  const pad = { top: 12, right: 4, bottom: 26, left: 40 };
  const innerW = Math.max(0, width - pad.left - pad.right);
  const innerH = height - pad.top - pad.bottom;
  const slot = points.length ? innerW / points.length : 0;
  const barW = Math.max(2, Math.min(28, slot * 0.62));
  const ticks = [0, max / 2, max];
  const labelEvery = Math.max(1, Math.ceil(points.length / Math.max(1, Math.floor(innerW / 64))));
  const fmtTick = (v) => (Number.isInteger(v) ? num(v) : v.toFixed(v < 1 ? 2 : 1));

  return (
    <div className="chart" ref={ref} style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={`${metric === "hours" ? "Hours" : "Plays"} per ${bucket}`} onMouseLeave={() => setHover(null)}>
          {ticks.map((t) => {
            const y = pad.top + innerH - (t / max) * innerH;
            return (
              <g key={t}>
                <line x1={pad.left} x2={width - pad.right} y1={y} y2={y} className="chart__grid" />
                <text x={pad.left - 8} y={y + 4} className="chart__tick" textAnchor="end">
                  {fmtTick(t)}
                </text>
              </g>
            );
          })}
          {points.map((p, i) => {
            const v = values[i];
            const h = v > 0 ? Math.max(barW < 6 ? 2 : barW, (v / max) * innerH) : 0;
            const x = pad.left + i * slot + (slot - barW) / 2;
            const y = pad.top + innerH - h;
            const active = hover === i;
            return (
              <g key={p.date}>
                <rect x={pad.left + i * slot} y={pad.top} width={slot} height={innerH} fill="transparent" onMouseEnter={() => setHover(i)} />
                {h > 0 && <rect x={x} y={y} width={barW} height={h} rx={Math.min(barW / 2, 6)} className={`chart__bar ${hover != null && !active ? "is-dim" : ""}`} pointerEvents="none" />}
                {i % labelEvery === 0 && (
                  <text x={pad.left + i * slot + slot / 2} y={height - 6} className="chart__tick" textAnchor="middle">
                    {bucketLabel(p.date, bucket)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
      {hover != null && points[hover] && (
        <div className="tooltip" style={{ left: Math.min(width - 170, Math.max(0, pad.left + hover * slot + slot / 2 - 85)), top: 0 }}>
          <strong>{bucketLabel(points[hover].date, bucket, true)}</strong>
          <span>{duration(points[hover].ms_played)}</span>
          <span className="muted">{num(points[hover].plays)} plays</span>
        </div>
      )}
    </div>
  );
}

// Weekday x hour heatmap, one sequential hue.
export function Heatmap({ data, metric = "ms_played" }) {
  const [hover, setHover] = useState(null);
  const grid = data[metric];
  const max = Math.max(1, ...grid.flat());
  const total = grid.flat().reduce((a, b) => a + b, 0) || 1;
  return (
    <div className="heatmap" onMouseLeave={() => setHover(null)}>
      <div className="heatmap__grid" role="grid" aria-label="Listening by weekday and hour">
        <span />
        {Array.from({ length: 24 }, (_, h) => (
          <span key={h} className="heatmap__hour">
            {h % 3 === 0 ? hourLabel(h).replace(/\s/g, "") : ""}
          </span>
        ))}
        {grid.map((row, d) => (
          <Row key={d} d={d} row={row} max={max} setHover={setHover} hover={hover} />
        ))}
      </div>
      <div className="heatmap__foot">
        <div className="heatmap__legend">
          <span>Less</span>
          {[0.08, 0.3, 0.55, 0.8, 1].map((v) => (
            <i key={v} style={{ "--v": v }} />
          ))}
          <span>More</span>
        </div>
        <div className="heatmap__readout" aria-live="polite">
          {hover ? (
            <>
              <strong>
                {WEEKDAYS[hover.d]} {hourLabel(hover.h)}
              </strong>{" "}
              · {metric === "ms_played" ? duration(grid[hover.d][hover.h]) : `${num(grid[hover.d][hover.h])} plays`} · {pct(grid[hover.d][hover.h] / total, 1)} of listening
            </>
          ) : (
            <span className="muted">Hover a cell for details</span>
          )}
        </div>
      </div>
    </div>
  );
}

function Row({ d, row, max, setHover, hover }) {
  return (
    <>
      <span className="heatmap__day">{WEEKDAYS[d]}</span>
      {row.map((v, h) => {
        const level = v ? 0.06 + 0.94 * (v / max) ** 1.4 : 0;
        const active = hover && hover.d === d && hover.h === h;
        return <i key={h} role="gridcell" className={`heatmap__cell ${active ? "is-active" : ""}`} style={{ "--v": level }} onMouseEnter={() => setHover({ d, h })} />;
      })}
    </>
  );
}

// Horizontal share bars.
export function ShareBars({ items, valueLabel }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="sharebars">
      {items.map((i) => (
        <li key={i.label}>
          <div className="sharebars__row">
            <span>{i.label}</span>
            <span className="muted tabular">{valueLabel(i)}</span>
          </div>
          <div className="sharebars__track">
            <div className="sharebars__fill" style={{ width: `${(i.value / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

// 24 small bars: a rate per hour.
export function HourBars({ values, format = (v) => pct(v), height = 120 }) {
  const [hover, setHover] = useState(null);
  const max = Math.max(0.0001, ...values.filter((v) => v != null));
  return (
    <div className="hourbars" style={{ height }} onMouseLeave={() => setHover(null)}>
      {values.map((v, h) => (
        <div key={h} className="hourbars__col" onMouseEnter={() => setHover(h)}>
          <div className={`hourbars__bar ${hover != null && hover !== h ? "is-dim" : ""}`} style={{ height: v == null ? 0 : `${Math.max(4, (v / max) * 100)}%` }} />
          {h % 6 === 0 && <span className="hourbars__label">{hourLabel(h).replace(/\s/g, "")}</span>}
        </div>
      ))}
      {hover != null && (
        <div className="hourbars__readout">
          {hourLabel(hover)}: <strong>{values[hover] == null ? "no data" : format(values[hover])}</strong>
        </div>
      )}
    </div>
  );
}

