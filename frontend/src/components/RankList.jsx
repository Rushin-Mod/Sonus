import { duration, num } from "../lib/format";
import { Artwork, Icon, Skeleton } from "./ui";

// A ranked list with a share bar behind each row.
export function RankList({ items, kind, metric = "plays", loading, compactRows = false }) {
  if (loading && !items) {
    return (
      <ol className="ranklist">
        {Array.from({ length: compactRows ? 5 : 10 }, (_, i) => (
          <li key={i} className="rank">
            <Skeleton w={44} h={44} r={8} />
            <div style={{ flex: 1 }}>
              <Skeleton w="60%" h={14} />
              <Skeleton w="35%" h={12} style={{ marginTop: 8 }} />
            </div>
          </li>
        ))}
      </ol>
    );
  }
  if (!items?.length) return <p className="muted pad">Nothing played in this range.</p>;
  const value = (i) => (metric === "time" ? i.ms_played : i.plays);
  const max = Math.max(1, ...items.map(value));
  return (
    <ol className={`ranklist ${compactRows ? "ranklist--compact" : ""}`}>
      {items.map((item, idx) => (
        <li key={item.id} className="rank">
          <span className="rank__n tabular">{idx + 1}</span>
          <Artwork src={item.image} name={item.name} size={compactRows ? 40 : 48} round={kind === "artists"} />
          <div className="rank__body">
            <div className="rank__name">
              {item.url ? (
                <a href={item.url} target="_blank" rel="noreferrer" title="Open in Spotify">
                  {item.name}
                </a>
              ) : (
                item.name
              )}
            </div>
            <div className="rank__sub">{kind === "artists" ? `${num(item.tracks)} tracks` : item.artist}</div>
            <div className="rank__bar" aria-hidden="true">
              <i style={{ width: `${(value(item) / max) * 100}%` }} />
            </div>
          </div>
          <div className="rank__value">
            <strong className="tabular">{metric === "time" ? duration(item.ms_played) : num(item.plays)}</strong>
            <span className="muted">{metric === "time" ? `${num(item.plays)} plays` : duration(item.ms_played)}</span>
          </div>
        </li>
      ))}
    </ol>
  );
}

export function SpotifyLink({ href }) {
  if (!href) return null;
  return (
    <a className="iconlink" href={href} target="_blank" rel="noreferrer" aria-label="Open in Spotify">
      <Icon name="external" size={14} />
    </a>
  );
}
