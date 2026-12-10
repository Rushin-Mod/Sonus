import { useEffect, useState } from "react";
import { useApp } from "../App";
import { TimelineChart } from "../components/charts";
import { RankList } from "../components/RankList";
import { Artwork, Card, Delta, Empty, ErrorNote, Segmented, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { change, dateLabel, duration, hours, num, pct, relative, timeLabel } from "../lib/format";
import { useAsync } from "../lib/hooks";
import { previousLabel, rangeLabel } from "../lib/range";

export default function Overview() {
  const { range, selection, dataVersion, navigate } = useApp();
  const [metric, setMetric] = useState("hours");
  const summary = useAsync(() => api.summary(range), [range, dataVersion]);
  const timeline = useAsync(() => api.timeline(range), [range, dataVersion]);
  const artists = useAsync(() => api.top("artists", range, { limit: 6 }), [range, dataVersion]);
  const tracks = useAsync(() => api.top("tracks", range, { limit: 6 }), [range, dataVersion]);
  const recent = useAsync(() => api.history({}, { limit: 8 }), [dataVersion]);

  // Artwork is fetched in the background; look again shortly after.
  useArtworkRefresh([artists, tracks, recent]);

  const s = summary.data;
  const prev = s?.previous;
  const prevName = previousLabel(selection);

  if (s && s.plays === 0 && selection.id === "all") {
    return (
      <Empty title="No listening history yet" action={<button className="btn btn--primary" onClick={() => navigate("/data")}>Import or sync</button>}>
        Sonus saves new plays every 20 minutes. To see your past years too, import your Spotify data export.
      </Empty>
    );
  }

  return (
    <div className="stack">
      <ErrorNote error={summary.error} onRetry={summary.reload} />
      <section className="hero">
        <div className="hero__main">
          <p className="kicker">{rangeLabel(selection)}</p>
          {s ? (
            <>
              <h2 className="hero__number">
                {hours(s.ms_played)}
                <span>hours</span>
              </h2>
              <p className="hero__line">
                {num(s.plays)} plays of {num(s.unique_tracks)} tracks by {num(s.unique_artists)} artists
                {prev && (
                  <>
                    {" "}
                    <Delta value={change(s.ms_played, prev.ms_played)} label={prevName} />
                    <span className="muted"> vs {prevName}</span>
                  </>
                )}
              </p>
            </>
          ) : (
            <>
              <Skeleton h={88} w={280} r={12} />
              <Skeleton h={18} w={360} style={{ marginTop: 16 }} />
            </>
          )}
        </div>
        <dl className="stats">
          <Stat label="Plays" value={s && num(s.plays)} delta={prev && change(s.plays, prev.plays)} />
          <Stat label="Artists" value={s && num(s.unique_artists)} delta={prev && change(s.unique_artists, prev.unique_artists)} />
          <Stat label="Albums" value={s && num(s.unique_albums)} />
          <Stat label="Per active day" value={s && duration(s.avg_ms_per_active_day)} />
          <Stat label="Days listened" value={s && num(s.days_active)} />
          <Stat label="Skip rate" value={s && pct(s.skip_rate)} hint="Plays you skipped, where Spotify recorded it" />
        </dl>
      </section>

      <Card
        kicker="Listening over time"
        title={timeline.data ? `${metric === "hours" ? "Hours" : "Plays"} per ${timeline.data.bucket}` : " "}
        action={<Segmented size="sm" label="Measure" value={metric} onChange={setMetric} options={[{ value: "hours", label: "Hours" }, { value: "plays", label: "Plays" }]} />}
      >
        {timeline.data ? (
          timeline.data.points.length ? (
            <TimelineChart points={timeline.data.points} bucket={timeline.data.bucket} metric={metric} />
          ) : (
            <p className="muted pad">Nothing played in this range.</p>
          )
        ) : (
          <Skeleton h={240} />
        )}
        {s?.estimated_plays > 0 && (
          <p className="footnote">
            {num(s.estimated_plays)} plays saved by live sync count as the full track length until a Spotify data export gives their exact time.
          </p>
        )}
      </Card>

      <div className="grid-2">
        <Card kicker="Top artists" title="Who you played most" action={<button className="btn btn--ghost btn--sm" onClick={() => navigate("/top")}>See all</button>}>
          <RankList items={artists.data} kind="artists" loading={artists.loading} compactRows />
        </Card>
        <Card kicker="Top tracks" title="On repeat" action={<button className="btn btn--ghost btn--sm" onClick={() => navigate("/top")}>See all</button>}>
          <RankList items={tracks.data} kind="tracks" loading={tracks.loading} compactRows />
        </Card>
      </div>

      <Card kicker="Recently played" title="Latest plays" action={<button className="btn btn--ghost btn--sm" onClick={() => navigate("/history")}>Full history</button>}>
        <ul className="recent">
          {(recent.data?.items || []).map((p) => (
            <li key={p.id}>
              <Artwork src={p.image} name={p.track} size={52} />
              <div>
                <a className="recent__track" href={p.url} target="_blank" rel="noreferrer">
                  {p.track}
                </a>
                <span className="muted">{p.artist}</span>
              </div>
              <time className="muted" title={`${dateLabel(p.played_at)} ${timeLabel(p.played_at)}`}>
                {relative(p.played_at)}
              </time>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function Stat({ label, value, delta, hint }) {
  return (
    <div className="stat" title={hint}>
      <dt>{label}</dt>
      <dd>
        {value ?? <Skeleton h={26} w={70} />}
        {delta != null && <Delta value={delta} />}
      </dd>
    </div>
  );
}

export function useArtworkRefresh(queries) {
  const [tries, setTries] = useState(0);
  const missing = queries.some((q) => {
    const items = Array.isArray(q.data) ? q.data : q.data?.items;
    return items?.some((i) => !i.image);
  });
  useEffect(() => {
    if (!missing || tries >= 4) return undefined;
    const id = setTimeout(() => {
      queries.forEach((q) => q.reload());
      setTries((t) => t + 1);
    }, 2500 + tries * 2500);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [missing, tries]);
}
