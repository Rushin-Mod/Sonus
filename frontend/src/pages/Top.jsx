import { useState } from "react";
import { useApp } from "../App";
import { RankList } from "../components/RankList";
import { Artwork, Card, ErrorNote, Segmented, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { duration, num } from "../lib/format";
import { useAsync } from "../lib/hooks";
import { rangeLabel } from "../lib/range";
import { useArtworkRefresh } from "./Overview";

const KINDS = [
  { value: "artists", label: "Artists" },
  { value: "tracks", label: "Tracks" },
  { value: "albums", label: "Albums" },
];

export default function Top() {
  const { range, selection, dataVersion } = useApp();
  const [kind, setKind] = useState("artists");
  const [order, setOrder] = useState("plays");
  const [source, setSource] = useState("sonus");
  const [spotifyRange, setSpotifyRange] = useState("short_term");

  const ours = useAsync(() => (source === "sonus" ? api.top(kind, range, { limit: 50, order }) : Promise.resolve(null)), [kind, order, range, source, dataVersion]);
  const theirs = useAsync(
    () => (source === "spotify" && kind !== "albums" ? api.spotifyTop(kind, spotifyRange) : Promise.resolve(null)),
    [kind, spotifyRange, source],
  );
  useArtworkRefresh([ours]);

  const items = ours.data || [];
  const podium = items.slice(0, 3);

  return (
    <div className="stack">
      <div className="toolbar">
        <Segmented label="Ranking" value={kind} onChange={setKind} options={source === "spotify" ? KINDS.slice(0, 2) : KINDS} />
        <div className="toolbar__right">
          {source === "sonus" ? (
            <Segmented size="sm" label="Rank by" value={order} onChange={setOrder} options={[{ value: "plays", label: "By plays" }, { value: "time", label: "By time" }]} />
          ) : (
            <Segmented
              size="sm"
              label="Spotify range"
              value={spotifyRange}
              onChange={setSpotifyRange}
              options={[{ value: "short_term", label: "4 weeks" }, { value: "medium_term", label: "6 months" }, { value: "long_term", label: "1 year" }]}
            />
          )}
          <Segmented
            size="sm"
            label="Source"
            value={source}
            onChange={(v) => {
              setSource(v);
              if (v === "spotify" && kind === "albums") setKind("artists");
            }}
            options={[{ value: "sonus", label: "Your history" }, { value: "spotify", label: "Spotify's view" }]}
          />
        </div>
      </div>

      {source === "sonus" ? (
        <>
          <ErrorNote error={ours.error} onRetry={ours.reload} />
          <div className="podium">
            {(ours.data ? podium : [null, null, null]).map((item, i) =>
              item ? (
                <a key={item.id} className={`podium__item podium__item--${i + 1}`} href={item.url || undefined} target="_blank" rel="noreferrer">
                  <div className="podium__art">
                    <Artwork src={item.image_large || item.image} name={item.name} size={400} round={kind === "artists"} />
                  </div>
                  <span className="podium__rank">{i + 1}</span>
                  <div className="podium__text">
                    <strong>{item.name}</strong>
                    {kind !== "artists" && <span className="muted">{item.artist}</span>}
                    <span className="podium__value tabular">{order === "time" ? duration(item.ms_played) : `${num(item.plays)} plays`}</span>
                  </div>
                </a>
              ) : (
                <div key={i} className="podium__item">
                  <Skeleton h={180} r={16} />
                </div>
              ),
            )}
          </div>
          <Card kicker={rangeLabel(selection)} title={`Top ${kind} ${order === "time" ? "by listening time" : "by plays"}`}>
            <RankList items={ours.data && items.slice(3)} kind={kind} metric={order} loading={ours.loading} />
            {ours.data && items.length <= 3 && items.length > 0 && <p className="muted pad">That's everything in this range.</p>}
          </Card>
        </>
      ) : (
        <Card kicker="Spotify's own ranking" title={`Spotify's top ${kind}`}>
          <p className="footnote" style={{ marginTop: 0 }}>
            Spotify ranks with its own formula over a fixed window, so it won't match your play counts exactly.
          </p>
          <ErrorNote error={theirs.error} onRetry={theirs.reload} />
          <ol className="ranklist">
            {(theirs.data || []).map((item, idx) => (
              <li key={item.id} className="rank">
                <span className="rank__n tabular">{idx + 1}</span>
                <Artwork src={item.image} name={item.name} size={48} round={kind === "artists"} />
                <div className="rank__body">
                  <div className="rank__name">
                    <a href={item.url} target="_blank" rel="noreferrer">
                      {item.name}
                    </a>
                  </div>
                  {item.sub && <div className="rank__sub">{item.sub}</div>}
                </div>
              </li>
            ))}
          </ol>
          {theirs.loading && !theirs.data && <Skeleton h={300} />}
        </Card>
      )}
    </div>
  );
}
