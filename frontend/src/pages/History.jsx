import { useEffect, useState } from "react";
import { useApp } from "../App";
import { Artwork, Empty, ErrorNote, Icon, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { duration, num, timeLabel, trackTime } from "../lib/format";

export default function History() {
  const { range, dataVersion } = useApp();
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [items, setItems] = useState(null);
  const [next, setNext] = useState(null);
  const [error, setError] = useState(null);
  const [loadingMore, setLoadingMore] = useState(false);

  useEffect(() => {
    const id = setTimeout(() => setDebounced(query.trim()), 250);
    return () => clearTimeout(id);
  }, [query]);

  useEffect(() => {
    let alive = true;
    setError(null);
    api
      .history(range, { q: debounced, limit: 100 })
      .then((d) => alive && (setItems(d.items), setNext(d.next_before)))
      .catch((e) => alive && setError(e));
    return () => {
      alive = false;
    };
  }, [range, debounced, dataVersion]);

  const more = async () => {
    setLoadingMore(true);
    try {
      const d = await api.history(range, { q: debounced, limit: 100, before: next });
      setItems((xs) => [...xs, ...d.items]);
      setNext(d.next_before);
    } catch (e) {
      setError(e);
    } finally {
      setLoadingMore(false);
    }
  };

  const groups = [];
  for (const p of items || []) {
    const day = new Date(p.played_at).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    if (!groups.length || groups[groups.length - 1].day !== day) groups.push({ day, plays: [], ms: 0 });
    groups[groups.length - 1].plays.push(p);
    groups[groups.length - 1].ms += p.ms_played;
  }

  return (
    <div className="stack">
      <label className="search">
        <Icon name="search" />
        <input type="search" placeholder="Search tracks, artists or albums" value={query} onChange={(e) => setQuery(e.target.value)} />
      </label>
      <ErrorNote error={error} />
      {!items && !error && <Skeleton h={400} r={16} />}
      {items && !items.length && <Empty title={debounced ? `Nothing matches “${debounced}”` : "No plays in this range"} />}
      {groups.map((g) => (
        <section key={g.day} className="day">
          <header className="day__head">
            <h3>{g.day}</h3>
            <span className="muted">
              {num(g.plays.length)} plays · {duration(g.ms)}
            </span>
          </header>
          <ul className="plays">
            {g.plays.map((p) => (
              <li key={p.id} className={p.skipped ? "is-skipped" : ""}>
                <time className="tabular muted">{timeLabel(p.played_at)}</time>
                <Artwork src={p.image} name={p.track} size={40} />
                <div className="plays__main">
                  <a href={p.url} target="_blank" rel="noreferrer">
                    {p.track}
                  </a>
                  <span className="muted">
                    {p.artist}
                    {p.album ? ` · ${p.album}` : ""}
                  </span>
                </div>
                <div className="plays__meta">
                  {p.skipped && <span className="chip">Skipped</span>}
                  {p.platform && <span className="chip chip--quiet">{p.platform}</span>}
                  <span className="tabular muted" title={p.estimated ? "Track length (live sync doesn't report exact play time)" : "Time played"}>
                    {p.ms_played ? `${p.estimated ? "~" : ""}${trackTime(p.ms_played)}` : "–"}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {next && (
        <button className="btn btn--ghost btn--block" onClick={more} disabled={loadingMore}>
          {loadingMore ? "Loading…" : "Load more"}
        </button>
      )}
    </div>
  );
}
