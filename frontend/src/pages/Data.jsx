import { useEffect, useRef, useState } from "react";
import { useApp } from "../App";
import { Card, ErrorNote, Icon } from "../components/ui";
import { api } from "../lib/api";
import { dateLabel, num, relative, timeLabel } from "../lib/format";
import { useAsync, useInterval } from "../lib/hooks";

const KIND_LABEL = { live: "Live sync", import: "Archive import", migrate: "Upgrade from Sonus 1" };

export default function Data() {
  const { user, bumpData, reloadUser, dataVersion } = useApp();
  const status = useAsync(() => api.syncStatus(), [dataVersion]);
  const [syncing, setSyncing] = useState(false);
  const [syncError, setSyncError] = useState(null);
  const s = status.data;
  const running = s?.runs?.some((r) => r.status === "running");
  useInterval(() => status.reload(), running ? 2000 : 30_000);

  const syncNow = async () => {
    setSyncing(true);
    setSyncError(null);
    try {
      await api.syncNow();
      bumpData();
    } catch (e) {
      setSyncError(e);
      status.reload();
    } finally {
      setSyncing(false);
    }
  };

  const toggleAuto = async () => {
    await api.updateMe({ sync_enabled: !user.sync_enabled });
    reloadUser();
    status.reload();
  };

  return (
    <div className="stack data">
      <div className="grid-2">
        <Card kicker="Live sync" title={s?.connected ? "Connected to Spotify" : "Not connected"}>
          <p className="muted">
            Spotify only remembers your last 50 plays, so Sonus saves them {s?.interval_minutes ? `every ${s.interval_minutes} minutes` : "when you press Sync now (background sync is off in .env)"} while it's running. If Sonus is off for longer than about 50 songs, those plays are lost until you import a new data export.
          </p>
          <dl className="facts">
            <div>
              <dt>Last sync</dt>
              <dd>{s?.last_success_at ? `${relative(s.last_success_at)} (${timeLabel(s.last_success_at)})` : "never"}</dd>
            </div>
            <div>
              <dt>Next sync</dt>
              <dd>{!user.sync_enabled ? "automatic sync is off" : s?.next_sync_at ? relative(Math.max(s.next_sync_at, Date.now())) : "soon"}</dd>
            </div>
            <div>
              <dt>Plays from live sync</dt>
              <dd className="tabular">{num(s?.plays.live)}</dd>
            </div>
            <div>
              <dt>Plays from archives</dt>
              <dd className="tabular">{num(s?.plays.archive)}</dd>
            </div>
          </dl>
          <ErrorNote error={syncError} />
          <div className="row">
            {s?.connected ? (
              <button className="btn btn--primary" onClick={syncNow} disabled={syncing}>
                <Icon name="sync" size={16} className={syncing ? "spin" : ""} /> {syncing ? "Syncing…" : "Sync now"}
              </button>
            ) : (
              <a className="btn btn--primary" href="/api/auth/login">
                Connect Spotify
              </a>
            )}
            <label className="switch">
              <input type="checkbox" checked={user.sync_enabled} onChange={toggleAuto} />
              <span />
              Automatic sync
            </label>
          </div>
          {s?.gaps?.length > 0 && (
            <div className="note note--warn">
              <Icon name="warning" />
              <div>
                <strong>Some plays were missed.</strong> Sonus wasn't running often enough to catch everything between{" "}
                {s.gaps.map((g, i) => (
                  <span key={i}>
                    {i > 0 && "; "}
                    {dateLabel(g.from)} and {dateLabel(g.to)}
                  </span>
                ))}
                . Request a new “Extended streaming history” export from Spotify and import it below to fill the gap.
              </div>
            </div>
          )}
        </Card>

        <ImportCard onDone={() => (bumpData(), status.reload())} />
      </div>

      <Card kicker="Activity" title="Recent syncs and imports">
        <ul className="runs">
          {(s?.runs || []).map((r) => (
            <li key={r.id}>
              <span className={`dot ${r.status === "error" ? "dot--error" : r.status === "running" ? "dot--busy" : "dot--live"}`} />
              <div>
                <strong>{KIND_LABEL[r.kind] || r.kind}</strong>
                <span className="muted">
                  {" "}
                  · {dateLabel(r.started_at, { day: "numeric", month: "short" })} {timeLabel(r.started_at)}
                  {r.trigger === "schedule" ? " · automatic" : ""}
                </span>
                <p className="muted runs__detail">
                  {r.status === "running"
                    ? "Running…"
                    : r.status === "error"
                      ? r.message
                      : `${num(r.inserted)} new${r.merged ? `, ${num(r.merged)} merged` : ""}${r.duplicates ? `, ${num(r.duplicates)} already saved` : ""}${r.message ? ` · ${r.message}` : ""}`}
                </p>
              </div>
            </li>
          ))}
          {s && !s.runs.length && <li className="muted">Nothing yet.</li>}
        </ul>
      </Card>

      <Card kicker="Account" title={user.display_name}>
        <div className="row row--wrap">
          <a className="btn btn--ghost" href="/api/me/export.csv">
            Download my history (CSV)
          </a>
          <button className="btn btn--ghost" onClick={() => api.logoutEverywhere().then(() => (window.location.href = "/"))}>
            Sign out on all devices
          </button>
          <DeleteAccount />
        </div>
        <p className="footnote">Time zone: {user.timezone}. Sonus follows your browser's time zone for days and hours.</p>
      </Card>
    </div>
  );
}

function ImportCard({ onDone }) {
  const input = useRef(null);
  const [drag, setDrag] = useState(false);
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    if (!job || job.status !== "running") return undefined;
    const id = setInterval(async () => {
      try {
        const next = await api.importStatus(job.id);
        setJob(next);
        if (next.status !== "running") onDone();
      } catch (e) {
        setError(e);
      }
    }, 1500);
    return () => clearInterval(id);
  }, [job, onDone]);

  const send = async (file) => {
    if (!file) return;
    setError(null);
    setUploading(true);
    try {
      const { run_id } = await api.upload(file);
      setJob({ id: run_id, status: "running" });
    } catch (e) {
      setError(e);
    } finally {
      setUploading(false);
    }
  };

  return (
    <Card kicker="Your full history" title="Import a Spotify data export">
      <p className="muted">
        Request <strong>Extended streaming history</strong> on{" "}
        <a href="https://www.spotify.com/account/privacy/" target="_blank" rel="noreferrer">
          Spotify's privacy page
        </a>
        . It arrives by email within a few days as <code>my_spotify_data.zip</code>. Drop it here. Plays Sonus already has are merged, never doubled.
      </p>
      <button
        className={`dropzone ${drag ? "is-drag" : ""}`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => (e.preventDefault(), setDrag(true))}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          send(e.dataTransfer.files?.[0]);
        }}
        disabled={uploading || job?.status === "running"}
      >
        <Icon name="upload" size={22} />
        <strong>{uploading ? "Uploading…" : job?.status === "running" ? "Importing…" : "Drop the zip here, or click to choose"}</strong>
        <span className="muted">my_spotify_data.zip, Streaming_History_Audio_*.json, or a sonus.db</span>
      </button>
      <input ref={input} type="file" accept=".zip,.json,.db" hidden onChange={(e) => send(e.target.files?.[0])} />
      <ErrorNote error={error} />
      {job && job.status !== "running" && (
        <div className={`note ${job.status === "error" ? "note--error" : "note--ok"}`}>
          <Icon name={job.status === "error" ? "warning" : "check"} />
          <span>
            {job.status === "error" ? job.message : `Imported ${num(job.inserted)} new plays${job.merged ? ` and upgraded ${num(job.merged)} live plays with exact times` : ""}. ${num(job.duplicates)} were already saved.`}
          </span>
        </div>
      )}
    </Card>
  );
}

function DeleteAccount() {
  const [confirming, setConfirming] = useState(false);
  if (!confirming) {
    return (
      <button className="btn btn--danger-ghost" onClick={() => setConfirming(true)}>
        Delete my data
      </button>
    );
  }
  return (
    <span className="row confirm">
      <span>This deletes every play Sonus saved for you. Sure?</span>
      <button className="btn btn--danger" onClick={() => api.deleteMe().then(() => (window.location.href = "/"))}>
        Delete everything
      </button>
      <button className="btn btn--ghost" onClick={() => setConfirming(false)}>
        Cancel
      </button>
    </span>
  );
}
