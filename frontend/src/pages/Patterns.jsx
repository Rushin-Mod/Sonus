import { useState } from "react";
import { useApp } from "../App";
import { HourBars, Heatmap, ShareBars } from "../components/charts";
import { Card, ErrorNote, Segmented, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { WEEKDAYS, dateLabel, duration, hourLabel, num, pct } from "../lib/format";
import { useAsync } from "../lib/hooks";
import { rangeLabel } from "../lib/range";

export default function Patterns() {
  const { range, selection, dataVersion } = useApp();
  const [metric, setMetric] = useState("ms_played");
  const q = useAsync(() => api.patterns(range), [range, dataVersion]);
  const d = q.data;

  return (
    <div className="stack">
      <ErrorNote error={q.error} onRetry={q.reload} />
      <div className="tiles">
        <Tile label="Peak hour" value={d?.peak ? `${WEEKDAYS[d.peak.weekday]} ${hourLabel(d.peak.hour)}` : "–"} sub="when you listen most" loading={!d} />
        <Tile label="Current streak" value={d ? `${num(d.streak.current)} ${d.streak.current === 1 ? "day" : "days"}` : null} sub="days in a row with a play" loading={!d} />
        <Tile
          label="Longest streak"
          value={d ? `${num(d.streak.longest)} days` : null}
          sub={d?.streak.longest_ended ? `ended ${dateLabel(new Date(`${d.streak.longest_ended}T12:00`).getTime())}` : ""}
          loading={!d}
        />
        <Tile label="On shuffle" value={d ? pct(d.shuffle_share) : null} sub="of plays from your history" loading={!d} />
      </div>

      <Card
        kicker={rangeLabel(selection)}
        title="When you listen"
        action={<Segmented size="sm" label="Measure" value={metric} onChange={setMetric} options={[{ value: "ms_played", label: "Time" }, { value: "plays", label: "Plays" }]} />}
      >
        {d ? <Heatmap data={d.heatmap} metric={metric} /> : <Skeleton h={260} />}
      </Card>

      <div className="grid-2">
        <Card kicker="Skips" title="How often you skip, by hour">
          {d ? (
            d.hourly_skip_rate.some((v) => v != null) ? (
              <HourBars values={d.hourly_skip_rate} />
            ) : (
              <p className="muted pad">Skip data comes from your Spotify data export. Import it on the Data page.</p>
            )
          ) : (
            <Skeleton h={120} />
          )}
        </Card>
        <Card kicker="Devices" title="Where you listen">
          {d ? (
            d.platforms.length ? (
              <ShareBars items={d.platforms.map((p) => ({ label: p.name, value: p.ms_played, share: p.share }))} valueLabel={(i) => `${duration(i.value)} · ${pct(i.share)}`} />
            ) : (
              <p className="muted pad">Device data comes from your Spotify data export.</p>
            )
          ) : (
            <Skeleton h={120} />
          )}
        </Card>
      </div>
    </div>
  );
}

function Tile({ label, value, sub, loading }) {
  return (
    <div className="tile">
      <p className="kicker">{label}</p>
      {loading ? <Skeleton h={30} w="70%" /> : <p className="tile__value">{value}</p>}
      {sub && <p className="muted tile__sub">{sub}</p>}
    </div>
  );
}
